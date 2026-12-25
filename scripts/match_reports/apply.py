"""Add accepted extractions from work/all to the season files. Use --dry-run to only report."""
import collections, json, sys, urllib.parse
import find_reports as F, rules

sys.path.insert(0, str(F.REPO / 'scripts'))
from fill_events_from_wikipedia import load_matches, save_matches

TYPES = {'tries': ('Try', 5), 'conversions': ('Conversion', 2), 'penalties': ('Penalty', 3),
         'drop_goals': ('Drop goal', 3), 'penalty_tries': ('Penalty Try', 5)}


def events(side):
    """Stored event list. Penalty tries are worth 5 here: every season handled is before 2017."""
    out = []
    for kind, (name, value) in TYPES.items():
        for item in side.get(kind, []):
            player, minute = item if isinstance(item, list) else (None, item)
            player = player if isinstance(player, str) and player.lower() not in ('null', 'unknown', '') else None
            minute = minute if isinstance(minute, int) and 0 <= minute <= 100 else None
            out.append(dict(minute=minute, type=name, player=player, value=value))
    return sorted(out, key=lambda e: 999 if e['minute'] is None else e['minute'])


def accept(ex, match):
    """Both sides must add up to the score, with no more conversions than tries."""
    out = {}
    for s in ('home', 'away'):
        ev = events(ex[s])
        n = collections.Counter(e['type'] for e in ev)
        if sum(e['value'] for e in ev) != match[s]['score'] or n['Conversion'] > n['Try'] + n['Penalty Try']:
            return None
        out[s] = ev
    return out


def tries(ev):
    return tuple(sum(e['type'] in ('Try', 'Penalty Try') for e in ev[s]) for s in ('home', 'away'))


def main(dry_run):
    work = F.WORK / 'all'
    key = json.loads((work / 'key.json').read_text())
    accepted, stats = {}, collections.Counter()
    for mid, x in key.items():
        m = x['match']
        teams = {s: [k.replace('-', ' ') for k in F.keys(m[s]['team'])] + [m[s]['team']] for s in ('home', 'away')}
        text = (work / 'inputs' / f'{mid}.txt').read_text().split('REPORT:\n', 1)[1]
        r = rules.timeline(text, teams)
        r = (r and accept(r, m)) or ((b := rules.block(text, teams)) and accept(b, m))
        try:
            h = accept(json.loads((work / 'outputs' / f'{mid}.json').read_text()), m)
        except (FileNotFoundError, ValueError, KeyError, TypeError, AttributeError) as e:
            stats[f'bad output {type(e).__name__}'] += 1
            h = None
        stats['reports'] += 1
        stats['model'] += bool(h)
        stats['rules'] += bool(r)
        if h and r:
            stats['both'] += 1
            stats['both agree on tries'] += tries(h) == tries(r)
            if tries(h) != tries(r):
                print('disagree', mid, m['date'][:10], m['home']['team'], m['away']['team'], tries(h), tries(r), x['url'])
                stats['left out: disagreement'] += 1
                continue
        if h or r:
            accepted[(x['season'], m['date'], m['home']['team'], m['away']['team'])] = (h or r, x['url'])
    stats['accepted'] = len(accepted)
    for season in sorted({k[0] for k in accepted}):
        path = F.REPO / 'json' / f'{season}.json'
        matches = load_matches(path)
        for m in matches:
            hit = accepted.get((season, m['date'], m['home']['team'], m['away']['team']))
            if hit and not F.has_events(m):
                ev, url = hit
                for s in ev:
                    m[s]['scores'] = ev[s]
                m['events_source'] = urllib.parse.urlsplit(url).netloc.removeprefix('www.')
                m['events_url'] = url
                stats[f'written {season}'] += 1
        if not dry_run:
            save_matches(path, matches)
    for k, v in sorted(stats.items()):
        print(f'{k}: {v}')


if __name__ == '__main__':
    main('--dry-run' in sys.argv)
