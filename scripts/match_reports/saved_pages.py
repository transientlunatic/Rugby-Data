"""Add line-ups and scorers from match reports saved on disk.

    python scripts/match_reports/saved_pages.py <folder> [--dry-run]

Rules only, no language model. Only facts are written to json/: names, shirt numbers,
substitution minutes, scorers, referee and attendance. No report text is kept, and the
saved pages must stay out of the repository.

A side's line-up is used only if exactly 15 starting places can be read. Scorers are used
only if both sides' events add up to the final score already held.
"""
import collections, datetime, html, itertools, json, re, sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(Path(__file__).parent), str(REPO / 'scripts'), str(REPO)]
from apply import accept  # noqa: E402
from rugby.player_names import _dump  # noqa: E402

# One entry per club: the names it is held under in json/ and the names the reports use for it.
CLUBS = {
    'Borders': ['Border Reivers', 'The Borders', 'Borders'], 'Bridgend': ['Bridgend'], 'Caerphilly': ['Caerphilly'],
    'Cardiff Rugby': ['Cardiff Rugby', 'Cardiff Blues', 'Cardiff', 'Blues'], 'Connacht Rugby': ['Connacht Rugby', 'Connacht'],
    'Ebbw Vale': ['Ebbw Vale', 'Ebbw'], 'Edinburgh Rugby': ['Edinburgh Rugby', 'Edinburgh Gunners', 'Edinburgh'],
    'Glasgow Warriors': ['Glasgow Warriors', 'Glasgow Rugby', 'Glasgow'],
    'Leinster Rugby': ['Leinster Rugby', 'Leinster Lions', 'Leinster'],
    'Scarlets': ['Llanelli Scarlets', 'Llanelli', 'Scarlets'], 'Munster Rugby': ['Munster Rugby', 'Munster'],
    'Neath': ['Neath'], 'Newport': ['Newport'], 'Pontypridd': ['Pontypridd'], 'Swansea': ['Swansea'],
    'Ulster Rugby': ['Ulster Rugby', 'Ulster'], 'Ospreys': ['Neath-Swansea Ospreys', 'Neath Swansea Ospreys', 'Ospreys'],
    'Dragons RFC': ['Newport Gwent Dragons', 'Newport-Gwent Dragons', 'Gwent Dragons', 'Dragons RFC', 'Dragons'],
    'Celtic Warriors': ['Celtic Warriors', 'Warriors'], 'Benetton Rugby': ['Benetton Rugby', 'Benetton Treviso', 'Treviso', 'Benetton'],
    'Aironi': ['Aironi'], 'Bath Rugby': ['Bath Rugby', 'Bath'], 'Bristol Bears': ['Bristol Bears', 'Bristol'],
    'Exeter Chiefs': ['Exeter Chiefs', 'Exeter'], 'Gloucester Rugby': ['Gloucester Rugby', 'Gloucester'],
    'Harlequins': ['Harlequins', 'NEC Harlequins', 'Quins'], 'Leeds Carnegie': ['Leeds Carnegie', 'Leeds Tykes', 'Leeds'],
    'Yorkshire Carnegie': ['Yorkshire Carnegie'], 'Leicester Tigers': ['Leicester Tigers', 'Leicester'],
    'London Irish': ['London Irish'], 'Wasps': ['London Wasps', 'Wasps'], 'Sale Sharks': ['Sale Sharks', 'Sale'],
    'Newcastle Falcons': ['Newcastle Falcons', 'Newcastle'], 'Northampton Saints': ['Northampton Saints', 'Northampton'],
    'Saracens': ['Saracens'], 'Worcester Warriors': ['Worcester Warriors', 'Worcester'], 'Agen': ['Agen'],
    'Beziers': ['Beziers'], 'Biarritz': ['Biarritz Olympique', 'Biarritz'], 'Bourgoin': ['Bourgoin'], 'Brive': ['Brive'],
    'Calvisano': ['Calvisano'], 'Castres': ['Castres Olympique', 'Castres'], 'Clermont': ['Clermont Auvergne', 'Clermont', 'Montferrand'],
    'Montauban': ['Montauban'], 'Perpignan': ['Perpignan'], 'Racing 92': ['Racing Metro', 'Racing 92', 'Racing'],
    'Stade Francais': ['Stade Francais'], 'Toulon': ['Toulon'], 'Toulouse': ['Stade Toulousain', 'Toulouse'], 'Viadana': ['Viadana'],
}
TEAM_OF = {a.lower(): club for club, al in CLUBS.items() for a in al}
TEAM = '|'.join(sorted((a for al in CLUBS.values() for a in al), key=len, reverse=True))
COMPETITIONS = ('celtic', 'euro-champions', 'euro-challenge', 'anglo-welsh-cup')


def club(name):
    return TEAM_OF.get(name.lower(), name)


# Shirt numbers in the order the reports list them: full back first, then the forwards.
SHIRTS = [15, 14, 13, 12, 11, 10, 9, 1, 2, 3, 4, 5, 6, 7, 8]
LABEL = re.compile(r'(?i)(?<![A-Za-z])(penalty tries|penalty try(?=\s*:)|tries|try|conversions?|cons?|penalties|'
                   r'penalty|pens?|drop[ -]?goals?|dgs?|t(?=:)|c(?=:)|p(?=:))\s*[:\-–]')
NOTES = re.compile(r'(?i)\(\s*c(?:apt(?:ain)?)?\s*\)|,?\s*\bcapt(?:ain)?\b\.?')
NAME = re.compile(r"(?:[A-Z][A-Za-z]?\.?\s){0,2}(?:(?:van|de|du|di|le|ten)\s)?[A-Z][A-Za-z'’\-]+(?:\s[A-Z][A-Za-z'’\-]+){0,2}$", re.I)


def clean(page):
    """Page text with one line per block element."""
    s = re.sub(r'(?is)<!--.*?-->|<script.*?</script>|<style.*?</style>', '', page)
    s = re.sub(r'\s+', ' ', s)
    s = re.sub(r'(?i)<(?:br|p|hr|/p|/div|div|/?tr|/?table|/?td)\b[^>]*>', '\n', s)
    s = html.unescape(re.sub(r'<[^>]+>', '', s)).replace('\xa0', ' ')
    return '\n'.join(line.strip() for line in s.split('\n') if line.strip())


def tidy(name):
    name = re.sub(r'\b([A-Z])\.\s*', r'\1 ', NOTES.sub('', name))
    return re.sub(r'\s+', ' ', name).strip(' .;:,')


def surname(name):
    parts = (name or '').split()
    return parts[-1].lower() if parts else ''


def find(name, names):
    """The one entry of names that name could refer to, or None."""
    name = tidy(name)
    hits = [n for n in names if n.lower() == name.lower()]
    if not hits:
        hits = [n for n in names if surname(n) == surname(name)]
        if len(hits) > 1 and len(name.split()) > 1:
            hits = [n for n in hits if n[0].lower() == name[0].lower()]
    return hits[0] if len(hits) == 1 else None


def unit(shirt):
    return 'front row' if shirt <= 3 else 'forward' if shirt <= 8 else 'half back' if shirt <= 10 else 'back'


ORDERS = {'backs first': SHIRTS, 'forwards first': list(range(1, 16)), 'full back to loose head': list(range(15, 0, -1))}


def order(starters, names, prior):
    """Shirt numbers for names as listed, or None if the order of the list cannot be told.

    Semicolons group a list by lines of the team, so the size of the first group settles it. Otherwise the
    positions each player has elsewhere in the data decide.
    """
    first = starters.split(';')[0].count(',') + 1 if ';' in starters else None
    if first in (1, 5, 7):
        return SHIRTS
    if first in (3, 8):
        return ORDERS['forwards first']
    fits = []
    for shirts in ORDERS.values():
        seen = [prior(n)[unit(k)] / sum(prior(n).values()) for k, n in zip(shirts, names) if prior(n)]
        fits.append((sum(seen) / len(seen) if len(seen) >= 5 else 0, shirts))
    fits.sort(key=lambda f: -f[0])
    return fits[0][1] if fits[0][0] >= 0.4 and fits[0][0] - fits[1][0] >= 0.12 else None


def lineup(starters, bench, prior):
    """Stored line-up from the text after 'Team:' and after 'Replacements:'."""
    subs = []  # (player on, player off, minute)

    def inline(m):
        sub = re.fullmatch(r'\s*(.*?)[\s,]+(\d+)\s*(?:mins?)?\s*', m[1])
        if sub:
            before = re.split(r'[,;:]', m.string[:m.start()])[-1]
            subs.append((tidy(sub[1]), tidy(before), int(sub[2])))
        return ''

    starters = re.sub(r'\(([^()]*)\)', inline, NOTES.sub('', starters))
    names = [tidy(n) for n in re.split(r'[,;:]|(?<=[a-z]{3})\.\s', starters) if tidy(n)]
    if len(names) == 14:  # a comma missing between two names
        names = [n for name in names for n in re.split(r'(?<=[a-z]{2}) (?=(?:[A-Z] ){1,2}[A-Z][a-z])', name)]
    if len(names) != 15:
        return None
    shirts = order(starters, names, prior)
    if not shirts:
        return None
    out, known = {}, []
    for shirt, name in zip(shirts, names):
        if NAME.match(name) and ' or ' not in name:
            out[str(shirt)] = {'name': name, 'on': [0], 'off': [], 'reds': [], 'yellows': []}
            known.append(name)

    spare = []
    bench = re.sub(r'\bmins?\b', '', NOTES.sub('', bench or ''))
    for part in re.split(r'[,;]|\.\s+(?=[A-Z][a-z])', bench):
        m = re.fullmatch(r'\s*(.*?)\s+for\s+(.*?)\s*\(?\s*(\d+)?\s*\)?\.?\s*', part)
        name = tidy(m[1] if m else re.sub(r'\(.*?\)', '', part))
        if not name or not NAME.match(name) or ' or ' in name or name.lower() == 'a n other':
            continue
        name = name[0].upper() + name[1:]
        if name.lower() not in (n.lower() for n in spare):
            spare.append(name)
        if m and m[3]:
            subs.append((name, tidy(m[2]), int(m[3])))
    for on, _, _ in subs:
        if not find(on, spare + known) and on.lower() not in (n.lower() for n in spare + known):
            spare.append(on)
    spare = [n for n in spare if n.lower() not in (k.lower() for k in known)]
    if len(spare) > 8:  # more than a bench: the text after the names was misread
        spare, subs = [], []
    for i, name in enumerate(spare):
        out[str(16 + i)] = {'name': name, 'on': [], 'off': [], 'reds': [], 'yellows': []}
    entries = {e['name']: e for e in out.values()}
    for on, off, minute in sorted(subs, key=lambda s: s[2]):
        on, off = find(on, list(entries)), find(off, list(entries))
        if on and off and on != off and 0 < minute <= 100:
            entries[on]['on'].append(minute)
            entries[off]['off'].append(minute)
    return out


def lineups(text, prior):
    """{team: line-up} for each 'Team: fifteen names' block, in page order. prior(team, name) gives the units
    a player has started in."""
    out = {}
    heads = list(re.finditer(rf'(?<![A-Za-z])({TEAM})\s*:', text))
    for i, m in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
        lines = text[m.end():end].strip().split('\n')
        first, *rest = re.split(r'\b(?:Replacements?|Reps|Subs)\b', lines[0], maxsplit=1)
        same = rest[0] if rest else ''
        if first.count(',') + first.count(';') < 13:
            continue
        bench = same
        if not bench and len(lines) > 1 and re.match(r'(?i)(replacements?|reps|subs)\b', lines[1]):
            bench = lines[1]
            if re.fullmatch(r'(?i)\w+\s*(\(from\))?\s*:?', bench) and len(lines) > 2:
                bench += lines[2]
        bench = re.sub(r'(?i)^\W*(replacements?|reps|subs)?\s*(\(from\))?\s*:?', '', bench.strip(' :'))
        bench = re.split(r'\b(?:Referee|Att|Scorers)\b', bench)[0]
        team = TEAM_OF[m[1].lower()]
        side = lineup(first, bench, lambda name: prior(team, name))
        if side and team not in out:
            out[team] = side
    return out


def kind_of(label):
    s = label.lower()
    if s.startswith('penalty tr'):
        return 'penalty_tries'
    if s.startswith('t'):
        return 'tries'
    if s.startswith('c'):
        return 'conversions'
    return 'drop_goals' if s.startswith('d') else 'penalties'


def scorers(seg):
    """[(name or None, count)] from the text after one label."""
    out = []
    for part in re.split(r',|;|\band\b|&', seg):
        m = re.match(r"\s*([A-Za-z][A-Za-z .'’\-]*?)\s*(?:\(\s*(\d+)\s*\)|(\d+))?\s*[.;:]?\s*$", part)
        if not m or len(m[1].split()) > 4:
            break
        out.append((tidy(m[1]), int(m[2] or m[3] or 1)))
    return out


def blocks(text):
    """Scorer blocks as (team or None, {kind: [names]}). Penalty tries go under their own kind."""
    out, team, cur = [], None, None

    def close():
        nonlocal cur
        if cur:
            out.append((team, cur))
        cur = None

    # A line can run on into the other side's scorers.
    text = re.sub(rf'(?<=[.;]) (?=(?:{TEAM})\s*:)', '\n', text)
    for line in text.split('\n'):
        line = line.lstrip('>|- ')
        head = re.match(rf'(?i)(?:scorers\s*:\s*)?({TEAM})\s*(?:\(\d+\)\s*\d+\s*:?|:(?=\s*$)|:(?=\s*(?:{LABEL.pattern[4:]})))', line)
        if head:
            close()
            team, line = TEAM_OF[head[1].lower()], line[head.end():]
        line = re.sub(r'(?i)^scorers\s*:\s*', '', line)
        labels = list(LABEL.finditer(line))
        if not labels or line[:labels[0].start()].strip():
            if not head:
                close()
                team = None
            continue
        for i, m in enumerate(labels):
            kind = kind_of(m[1])
            found = scorers(line[m.end():labels[i + 1].start() if i + 1 < len(labels) else len(line)])
            if cur and (kind in cur or (kind == 'tries' and set(cur) - {'penalty_tries'})):
                close()
                team = None
            cur = cur or {}
            cur[kind] = []
            for name, n in found:
                if 'penalty' in name.lower():
                    cur.setdefault('penalty_tries', []).extend([None] * n)
                else:
                    cur[kind] += [name] * n
    close()
    return out


def match_scorers(found, match, teams):
    """Events for both sides if exactly one reading of the blocks adds up to the score."""
    options = {}
    for s in ('home', 'away'):
        own = [b for t, b in found if t == club(match[s]['team'])] or [b for t, b in found if t is None]
        options[s] = own + ([{}] if match[s]['score'] == 0 else [])
    good = []
    for h, a in itertools.product(options['home'], options['away']):
        if h is a:
            continue
        ex = {}
        for s, block in (('home', h), ('away', a)):
            lineup_held = match[s].get('lineup') or teams.get(club(match[s]['team']), {})
            names = [e['name'] for e in lineup_held.values()]
            ex[s] = {k: [None if k == 'penalty_tries' else [find(n, names) or n, None] for n in v]
                     for k, v in block.items()}
        ev = accept(ex, match)
        if ev and ev not in good:
            good.append(ev)
    return good[0] if len(good) == 1 else None


def summary(ev):
    return sorted((e['type'], surname(e['player'] or '')) for e in ev)


def positions():
    """prior(team, name) from the line-ups held in json/ that did not come from these reports."""
    seen = collections.defaultdict(collections.Counter)
    for path in (REPO / 'json').glob('*.json'):
        data = json.loads(path.read_text(encoding='utf-8'))
        for m in (data.get('matches', []) if isinstance(data, dict) else data):
            if m.get('lineup_source') == 'bbc.co.uk':
                continue
            for s in ('home', 'away'):
                side = m.get(s) if isinstance(m.get(s), dict) else {}
                team = side.get('team')
                if not isinstance(team, str):
                    continue
                for shirt, player in (side.get('lineup') or {}).items():
                    if player.get('name') and str(shirt).isdigit() and 1 <= int(shirt) <= 15:
                        seen[club(team), surname(player['name'])][unit(int(shirt))] += 1
    return seen


def learn(seen, texts):
    """A prior which also counts the line-ups these reports settle, so those settle others."""
    def prior(team, name):
        return counts.get((team, surname(name)))

    counts = seen
    for _ in range(3):
        found = collections.defaultdict(collections.Counter, {k: v.copy() for k, v in seen.items()})
        for text in texts:
            for team, side in lineups(text, prior).items():
                for shirt, player in side.items():
                    if int(shirt) <= 15:
                        found[team, surname(player['name'])][unit(int(shirt))] += 1
        counts = found
    return prior


def main(folder, dry_run):
    saved = [clean(p.read_text(encoding='latin-1')) for p in sorted(Path(folder).rglob('*.stm'))]
    prior = learn(positions(), saved)
    files, texts = {}, {}
    for path in sorted((REPO / 'json').glob('*.json')):
        season = re.fullmatch(r'(.+)-(\d{4})-\d{4}', path.stem)
        if season and season[1] in COMPETITIONS and 2001 <= int(season[2]) <= 2011:
            texts[path] = path.read_text(encoding='utf-8')
            files[path] = json.loads(texts[path])
    held_matches = collections.defaultdict(list)
    for path, data in files.items():
        for m in (data.get('matches', []) if isinstance(data, dict) else data):
            if isinstance(m.get('home'), dict) and isinstance(m['home'].get('score'), int):
                held_matches[frozenset((club(m['home']['team']), club(m['away']['team'])))].append((path, m))

    pages = []
    for path in sorted(Path(folder).rglob('*.stm')):
        raw = path.read_text(encoding='latin-1')
        date = re.search(r'OriginalPublicationDate" content="(\d{4})/(\d\d)/(\d\d)', raw)
        if not date:
            continue
        text = clean(raw)
        teams, found = lineups(text, prior), blocks(text)
        if teams or found:
            pages.append((not found, path, datetime.date(*map(int, date.groups())), text, teams, found))

    stats = collections.Counter()
    done, changed = set(), set()
    for _, path, date, text, teams, found in sorted(pages, key=lambda p: (p[0], str(p[1]))):
        labelled = set(teams) if len(teams) == 2 else set(teams) | {t for t, _ in found if t}
        # Reports only: a page published before the match can only be a preview.
        near = [(f, m) for f, m in held_matches.get(frozenset(labelled), [])
                if len(labelled) == 2 and 0 <= (date - datetime.date.fromisoformat(m['date'][:10])).days <= 2]
        if len(near) != 1:
            stats['pages without a match held'] += 1
            continue
        source_file, m = near[0]
        done.add((source_file, m['date'], m['home']['team']))
        url = 'http://news.bbc.co.uk/' + path.as_posix().split('news.bbc.co.uk/', 1)[-1]
        for s in ('home', 'away'):
            side = teams.get(club(m[s]['team']))
            if side and not m[s].get('lineup'):
                m[s]['lineup'] = side
                m['lineup_source'], m['lineup_url'] = 'bbc.co.uk', url
                stats['line-ups added'] += 1
                changed.add(source_file)
        ev = match_scorers(found, m, teams)
        held = any(m[s].get('scores') for s in ('home', 'away'))
        if ev and not held:
            for s in ev:
                m[s]['scores'] = ev[s]
            m['events_source'], m['events_url'] = 'bbc.co.uk', url
            stats['matches given scorers'] += 1
            changed.add(source_file)
        elif ev:
            same = all(summary(ev[s]) == summary(m[s].get('scores', [])) for s in ev)
            stats['scorers already held, ' + ('agree' if same else 'differ')] += 1
            if not same:
                print('differs from held:', path.stem, m['date'][:10], m['home']['team'], m['away']['team'])
        else:
            stats['pages with no scorers that add up'] += 1
        for field, pattern in (('referee', r"(?m)Referee\s*:?\s*:\s*([A-Z][A-Za-z'’ ]+?)\s*(?:\(|\.|$)"),
                               ('attendance', r'(?m)\bAtt(?:endance)?\s*:\s*([\d,]{3,})')):
            hit = re.search(pattern, text)
            if hit and not m.get(field):
                value = hit[1].strip()
                m[field] = int(value.replace(',', '')) if field == 'attendance' else value
                stats[f'{field} added'] += 1
                changed.add(source_file)
    stats['matches'] = len(done)
    if not dry_run:
        for path in changed:
            path.write_text(_dump(files[path], texts[path]), encoding='utf-8')
    for k, v in sorted(stats.items()):
        print(f'{k}: {v}')


if __name__ == '__main__':
    args = [a for a in sys.argv[1:] if a != '--dry-run']
    main(args[0], '--dry-run' in sys.argv)
