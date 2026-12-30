"""Repair line-ups taken from Sky Sports by the old scraper.

    python scripts/repair_sky_lineups.py <cache folder> [--dry-run]

Sky's pages give wrong and repeated shirt numbers. The old scraper keyed players by number, so some were lost, and it
counted any number up to 15 as a starter. The pages' player lists, replacements and event minutes are sound.

For each faulty side this reads Sky's page again and takes the shirt numbers from ESPN. Where ESPN has no line-up,
the starters are Sky's squad less its replacements, and their numbers are inferred from where each player wears them
elsewhere in the data; the match then lists that side under ``positions_inferred``.
"""
import collections
import difflib
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

import requests
from bs4 import BeautifulSoup

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
from rugby.player_names import _dump, _fold  # noqa: E402
from rugby.scrapers import espn  # noqa: E402

espn.HEADERS = {}  # the default user agent: nothing personal goes to ESPN
EVENTS = {'substitution_on': 'on', 'substitution_off': 'off', 'yellow_card': 'yellows', 'red_card': 'reds'}
SIDES = ('home', 'away')


def coarse(shirt):
    return 'front row' if shirt <= 3 else 'lock' if shirt <= 5 else 'back row' if shirt <= 8 else \
        'half back' if shirt <= 10 else 'back'


def matches_of(data):
    return data.get('matches', []) if isinstance(data, dict) else data


def key(name):
    parts = _fold(name.replace('-', ' '))
    return (parts[-1].replace('mac', 'mc'), parts[0][0] if len(parts) > 1 else '') if parts else ('', '')


def whole(name):
    return tuple(_fold(name.replace('-', ' ')))


def pair(names, others):
    """{name: the one other it refers to}: the same full name, then surname and initial, then close spellings."""
    out, free = {}, list(others)
    for name in names:
        same = [o for o in free if whole(o) == whole(name)]
        if len(same) == 1:
            out[name] = same[0]
            free.remove(same[0])
    for loose in (False, True):
        for name in names:
            if name in out:
                continue
            last, initial = key(name)
            hits = []
            for other in free:
                l2, i2 = key(other)
                if initial and i2 and initial != i2:
                    continue
                if l2 == last or (loose and difflib.SequenceMatcher(None, l2, last).ratio() >= 0.85):
                    hits.append(other)
            if len(hits) == 1:
                out[name] = hits[0]
                free.remove(hits[0])
    return out


def sky_page(url, cache):
    path = cache / (re.sub(r'\W+', '_', url.split('rugby-union/')[-1]) + '.html')
    if not path.exists():
        for attempt in range(3):
            try:
                r = requests.get(url, timeout=30)
                if r.status_code == 200:
                    path.write_text(r.text, encoding='utf-8')
                    break
                if r.status_code == 404:
                    path.write_text('', encoding='utf-8')
                    break
            except requests.RequestException:
                pass
            time.sleep(3 * (attempt + 1))
        time.sleep(0.3)
    return path.read_text(encoding='utf-8') if path.exists() else ''


def sky_squads(page):
    """{'home': [player, ...], 'away': [...]}; each player says whether Sky lists them as a replacement."""
    groups = BeautifulSoup(page, 'html.parser').find_all('ul', class_='team-lineups__list-group')
    if len(groups) < 4:
        return {}

    def players(group):
        out = []
        for li in group.find_all('li'):
            number = li.find('span', class_='team-lineups__list-player-number')
            name = li.find('span', class_='team-lineups__list-player-name')
            if not name or not name.get_text(strip=True):
                continue
            p = {'number': number.get_text(strip=True) if number else '', 'name': ' '.join(name.get_text().split()),
                 'on': [], 'off': [], 'yellows': [], 'reds': []}
            for event in li.find_all('span', class_='team-lineups__list-events'):
                img = event.find('img')
                kind = img and EVENTS.get(img.get('src', '').split('/')[-1].removesuffix('.svg'))
                if kind:
                    p[kind] += [int(n) for n in re.findall(r"(\d+)'", event.get_text())]
            out.append(p)
        return out

    squads = {}
    for i, side in enumerate(SIDES):
        squad, bench = players(groups[2 * i]), collections.Counter(
            (p['number'], p['name']) for p in players(groups[2 * i + 1]))
        for p in squad:
            p['replacement'] = bench[p['number'], p['name']] > 0
            bench[p['number'], p['name']] -= 1
        # Sky sometimes lists a player twice, once with a hyphen and once without: keep one.
        seen = {}
        for p in squad:
            first = seen.setdefault(p['name'].replace('-', ' ').casefold(), p)
            if first is not p:
                for kind in EVENTS.values():
                    first[kind] = sorted(set(first[kind] + p[kind]))
                first['replacement'] = first['replacement'] and p['replacement']
        squads[side] = list(seen.values())
    return squads


@lru_cache(maxsize=None)
def season_events(slug, year):
    return espn.fetch_events(slug, year)


def cached_rosters(comp, match, cache):
    path = cache / f"espn_{comp}_{match['date'][:10]}_{re.sub(r'[^A-Za-z]+', '', match['home']['team'])}.json"
    if not path.exists():
        path.write_text(json.dumps(espn_rosters(comp, match)), encoding='utf-8')
    return {s: {int(k): v for k, v in r.items()} for s, r in json.loads(path.read_text(encoding='utf-8')).items()}


def espn_rosters(comp, match):
    league = espn.ESPN_LEAGUES.get(comp)
    if not league:
        return {}
    event, _ = espn.find_event(match, season_events(league['slug'], int(match['date'][:4])))
    if not event:
        return {}
    data = espn._get(f"{espn.BASE}/{league['slug']}/summary", event=event['id']) or {}
    out = {r.get('homeAway'): espn.lineup_from_roster(r.get('roster') or []) for r in data.get('rosters') or []}
    return {s: {int(k): v['name'] for k, v in lu.items()} for s, lu in out.items() if s in SIDES}


def entry(name, player, starter):
    p = player or {}
    on = sorted(set(p.get('on') or []))
    return {'name': name, 'on': ([0] if starter else []) + on, 'off': sorted(p.get('off') or []),
            'reds': sorted(p.get('reds') or []), 'yellows': sorted(p.get('yellows') or [])}


def agreement(lineup, prior):
    """How well the starters' units match where the same players wear shirts elsewhere."""
    seen = [prior[key(v['name'])][coarse(int(k))] / sum(prior[key(v['name'])].values())
            for k, v in lineup.items() if int(k) <= 15 and prior.get(key(v['name']))]
    return (sum(seen) / len(seen) if seen else 0), len(seen)


def from_espn(roster, squad, names, prior):
    if sum(1 for n in roster if n <= 15) != 15:
        return None
    links = pair([roster[n] for n in sorted(roster)], [p['name'] for p in squad])
    if len(links) < 0.8 * len(roster):
        return None
    by_name = {p['name']: p for p in squad}
    lineup, wrong = {}, 0
    for number, espn_name in sorted(roster.items()):
        player = by_name.get(links.get(espn_name))
        starter = number <= 15
        # Sky shows an ESPN starter coming on for the first time: ESPN's list is not who started.
        if starter and player and player['replacement'] and player['on']:
            starter, wrong = False, wrong + 1
        name = names.get(player['name'], player['name']) if player else espn_name
        lineup[str(number)] = entry(name, player, starter)
    if wrong > 1:
        return None
    # Sky's replacements list says who started; ESPN's numbers must not contradict it.
    started = [p for p in squad if not p['replacement']]
    if len(started) == 15 and sum(p['name'] in {links.get(roster[n]) for n in roster if n <= 15} for p in started) < 14:
        return None
    spare = max(max(roster), 15) + 1
    for p in squad:
        if p['name'] not in links.values() and (p['on'] or p['off']):
            lineup[str(spare)] = entry(names.get(p['name'], p['name']), p, not p['replacement'])
            spare += 1
    if sum(1 for v in lineup.values() if v['on'][:1] == [0]) != 15:
        return None
    score, known = agreement(lineup, prior)
    return lineup if known < 8 or score >= 0.7 else None


def assign(weights):
    """The shirt for each player that gives the largest total weight (exact, by dynamic programming)."""
    n = len(weights)
    best = {0: (0.0, ())}
    for i in range(n):
        step = {}
        for used, (total, chosen) in best.items():
            for j in range(n):
                if not used >> j & 1:
                    new, value = used | 1 << j, total + weights[i][j]
                    if new not in step or value > step[new][0]:
                        step[new] = (value, chosen + (j,))
        best = step
    return best[(1 << n) - 1][1]


def inferred(squad, names, shirts, prior):
    starters = [p for p in squad if not p['replacement']]
    if len(starters) != 15:
        return None
    full = [names.get(p['name'], p['name']) for p in starters]
    if sum(bool(shirts.get(key(n))) for n in full) < 11:
        return None
    weights = []
    for name in full:
        own, units = shirts.get(key(name), {}), prior.get(key(name), {})
        t, u = sum(own.values()) or 1, sum(units.values()) or 1
        weights.append([own.get(s, 0) / t + units.get(coarse(s), 0) / u for s in range(1, 16)])
    lineup = {str(j + 1): entry(full[i], starters[i], True) for i, j in enumerate(assign(weights))}
    for n, p in enumerate((p for p in squad if p['replacement']), 16):
        lineup[str(n)] = entry(names.get(p['name'], p['name']), p, False)
    score, _ = agreement(lineup, prior)
    return lineup if score >= 0.7 else None


def faulty(lineup, prior):
    if not lineup:
        return False
    for number, p in lineup.items():
        on = p.get('on') or []
        if 0 in on and max(on) > 0 and not any(o < max(on) for o in p.get('off') or []):
            return True
        if int(number) > 15 and p.get('off') and not on:
            return True
    score, known = agreement(lineup, prior)
    return sum(1 for k in lineup if int(k) <= 15) < 15 or (known >= 8 and score < 0.7)


def main(cache, dry_run):
    cache = Path(cache)
    cache.mkdir(parents=True, exist_ok=True)
    texts = {p: p.read_text(encoding='utf-8') for p in sorted((REPO / 'json').glob('*.json'))}
    files = {p: json.loads(t) for p, t in texts.items()}

    # Positions come only from line-ups that are not Sky's.
    shirts, prior = collections.defaultdict(collections.Counter), collections.defaultdict(collections.Counter)
    for data in files.values():
        for m in matches_of(data):
            if 'skysports' in str(m.get('url')) and m.get('lineup_source') not in ('espn', 'bbc.co.uk'):
                continue
            for s in SIDES:
                side = m.get(s) if isinstance(m.get(s), dict) else {}
                for k, v in (side.get('lineup') or {}).items():
                    if v.get('name') and str(k).isdigit() and 1 <= int(k) <= 15:
                        shirts[key(v['name'])][int(k)] += 1
                        prior[key(v['name'])][coarse(int(k))] += 1

    targets = []
    for path, data in files.items():
        for m in matches_of(data):
            if 'skysports' not in str(m.get('url')) or m.get('lineup_source'):
                continue
            sides = [s for s in SIDES if faulty(m[s].get('lineup'), prior)]
            if sides:
                targets.append((path, m, sides))
    print(len(targets), 'matches to repair', flush=True)
    with ThreadPoolExecutor(4) as pool:
        pages = list(pool.map(lambda t: sky_page(t[1]['url'], cache), targets))

    comps = [re.sub(r'-\d{4}-\d{4}$', '', t[0].stem) for t in targets]
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda c, t: cached_rosters(c, t[1], cache), comps, targets))

    stats, changed = collections.Counter(), set()
    for (path, m, sides), page in zip(targets, pages):
        squads = sky_squads(page)
        comp = re.sub(r'-\d{4}-\d{4}$', '', path.stem)
        rosters = None
        done = []
        for s in sides:
            if not squads.get(s):
                stats['left: no Sky line-up page'] += 1
                continue
            if rosters is None:
                rosters = cached_rosters(comp, m, cache)
            held = {v['name']: v for v in m[s]['lineup'].values()}
            names = pair([p['name'] for p in squads[s]], list(held))
            new = from_espn(rosters[s], squads[s], names, prior) if s in rosters else None
            how = 'numbers from ESPN'
            if not new:
                new, how = inferred(squads[s], names, shirts, prior), 'numbers inferred'
            if not new or len({v['name'] for v in new.values()}) != len(new):
                stats['left: could not be rebuilt'] += 1
                continue
            # Scorers follow a player whose name is now spelt another way.
            now = {v['name'] for v in new.values()}
            gone = [n for n in held if n not in now]
            moved = pair(gone, [n for n in now if n not in held])
            for n in gone:  # "Chris" for "Kris", or no forename at all: the surname alone, if only one has it
                same = [x for x in now if key(x)[0] == key(n)[0]]
                if n not in moved and len(same) == 1:
                    moved[n] = same[0]
            for event in m[s].get('scores') or []:
                if event.get('player') in moved:
                    event['player'] = moved[event['player']]
            m[s]['lineup'] = new
            done.append((s, how))
            stats[how] += 1
        if done:
            changed.add(path)
            guessed = [s for s, how in done if how == 'numbers inferred']
            if guessed:
                m['positions_inferred'] = guessed
            m['lineup_source'] = 'espn' if len(guessed) < len(done) else 'skysports'
    if not dry_run:
        for path in changed:
            path.write_text(_dump(files[path], texts[path]), encoding='utf-8')
    for k, v in sorted(stats.items()):
        print(f'{k}: {v}')


if __name__ == '__main__':
    args = [a for a in sys.argv[1:] if a != '--dry-run']
    main(args[0], '--dry-run' in sys.argv)
