"""Final regular-season placings for the leagues in the data (Celtic/URC,
Premiership, Top 14, Pro D2, RFU Championship, Super Rugby, Japan League One,
Six Nations).

Writes ``dashboard/data/league_placings.json``. Reuses the table logic from
``build_celtic_placings`` (4/2/0 + bonus points, playoffs removed by capping each
team at the regular-season game count). Where a season has no explicit cap,
the cap is ``2 * (clubs - 1)``, a double round robin (one game each for the
Six Nations).

Some seasons were not a single round robin: Super Rugby's conferences, Japan
League One's groups, and the 2019-20 and 2020-21 Pro14. Those are marked
``approx``: one table of all the clubs, built from the games each played and
ranked on competition points per game.
"""
import collections
import glob
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_celtic_placings as bc  # noqa: E402

ROOT = bc.ROOT
LEAGUES = {
    'celtic': 'Celtic League / Pro12 / Pro14 / URC',
    'premiership': 'Premiership',
    'top14': 'Top 14',
    'pro-d2': 'Pro D2',
    'championship': 'RFU Championship',
    'super-rugby': 'Super Rugby',
    'japan-league-one': 'Japan League One',
    'six-nations': 'Six Nations',
}
SKIP_SEASONS = {'celtic': {'2002-2003', '2026-2027'}}
# Conference Pro14 seasons: games per club before the playoffs.
APPROX_CAP = {'celtic': {'2019-2020': 15, '2020-2021': 16}}
UNEVEN = {'super-rugby', 'japan-league-one'}


bc.CANON.update({'Hartpury College': 'Hartpury', 'Hartpury University': 'Hartpury', 'Chinnor RFC Thame': 'Chinnor'})
SUFFIX = re.compile(r' (Rugby|Tigers|Saints|Chiefs|Sharks|Falcons|Bears|Warriors)$')


def short(name):
    return bc.SHORT.get(name) or SUFFIX.sub('', name)


def prepare(league, season, matches):
    """Return (matches, cap) with clubs that left the league mid-season removed."""
    if league == 'celtic':
        return matches, APPROX_CAP['celtic'].get(season) or bc.CAP.get(season)
    n = collections.Counter()
    for m in matches:
        n[m['h']] += 1
        n[m['a']] += 1
    if not n:
        return matches, None
    clubs = {t for t, c in n.items() if c >= 0.5 * max(n.values())}
    matches = [m for m in matches if m['h'] in clubs and m['a'] in clubs]
    if league in UNEVEN:
        # clubs that miss the playoffs play exactly the regular season
        played = collections.Counter(t for m in matches for t in (m['h'], m['a']))
        counts = sorted(played.values())
        low, median = counts[0], counts[len(counts) // 2]
        return matches, low if low >= 0.8 * median else median
    return matches, (1 if league == 'six-nations' else 2) * (len(clubs) - 1)


def build():
    out = []
    for league, label in LEAGUES.items():
        seasons = []
        for f in sorted(glob.glob(str(ROOT / f'json/{league}-*.json'))):
            found = re.fullmatch(rf'{league}-(\d{{4}}(?:-\d{{4}})?)\.json', Path(f).name)
            if not found:                       # e.g. japan-league-one-division-2
                continue
            season = found.group(1)
            if len(season) == 4:                # one-year names: the season ending that year
                season = f'{int(season) - 1}-{season}'
            if season in SKIP_SEASONS.get(league, ()):
                continue
            # the exclusions are for stray fixtures in club files; England belongs in the Six Nations
            exclude = set() if league == 'six-nations' else bc.EXCLUDE
            matches, cap = prepare(league, season, bc.load(f, exclude))
            if not matches or not cap or (league == 'super-rugby' and cap < 8):
                continue
            rows, tryfrac = bc.table(matches, cap)
            approx = league in UNEVEN or season in APPROX_CAP.get(league, ())
            if approx:
                rows.sort(key=lambda r: (-r['points'] / r['played'], -r['won'] / r['played'],
                                         -(r['pf'] - r['pa']) / r['played']))
                for i, r in enumerate(rows, 1):
                    r['position'] = i
            low = min(r['played'] for r in rows)
            if len(rows) < 4 or low < (1 if league == 'six-nations' else 0.5 * cap):
                # too little of the season to call it a placing; say so, because a club listed
                # under two names (a sponsor change) also lands here
                few = [r['team'] for r in rows if r['played'] < 0.5 * cap]
                print(f'skipping {league} {season}: fewest games {low} of {cap} ({few})', file=sys.stderr)
                continue
            for r in rows:
                r['short'] = short(r['team'])
            status = 'complete' if low == cap else 'near' if low >= 0.9 * cap else 'partial'
            if approx and status == 'complete' or season in APPROX_CAP.get(league, ()):
                status = 'approx'
            years = {str(m['date'])[:4] for m in matches}
            seasons.append(dict(season=season, year=years.pop() if len(years) == 1 else None,
                                status=status, games=cap, min_played=low,
                                try_bonus=tryfrac > 0.5, table=rows))
        seasons.sort(key=lambda s: s['season'])
        out.append(dict(league=league, label=label, seasons=seasons))
    return out


if __name__ == '__main__':
    data = build()
    (ROOT / 'dashboard/data/league_placings.json').write_text(json.dumps(data))
    for L in data:
        print(L['league'])
        for s in L['seasons']:
            print('  ', s['season'], s['status'], f"{s['min_played']}/{s['games']}", len(s['table']), [r['short'] for r in s['table'][:2]])
