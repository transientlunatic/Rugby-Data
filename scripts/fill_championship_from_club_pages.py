#!/usr/bin/env python3
"""Fill older RFU Championship seasons from Ultimate Rugby's club results pages.

The competition's own pages there only hold the current season, but each club's
results pages go back to about 2013. Only matches the season files already hold
are filled (club pages mix in cups and friendlies), and only where the date,
teams and score agree.

    PYTHONPATH=. python scripts/fill_championship_from_club_pages.py [--dry-run]
"""

import argparse
import collections
import re
from datetime import datetime, timezone
from pathlib import Path

from rugby.espn_sync import _apply_detail, _has_events, _same_fixture, load_matches, save_matches
from rugby.scrapers import ultimaterugby as ur
from rugby.scrapers.common import get_page
from rugby.scrapers.espn import same_team

FIRST_SEASON = 2012
# clubs found by following opponents from these pages
SEEDS = ['newcastle-falcons', 'nottingham', 'doncaster-knights', 'cornish-pirates', 'bedford-blues',
         'london-scottish', 'jersey-rfc', 'coventry-rugby', 'caldy-rfc', 'ealing-trailfinders']
# names the site uses now or then -> the ones in our files
ALIASES = {'Newcastle Red Bulls': 'Newcastle Falcons', 'Leeds Tykes': 'Yorkshire Carnegie',
           'Jersey RFC': 'Jersey Reds', 'Hartpury College RFC': 'Hartpury'}


def club_results(slug, now):
    """Every match on a club's results pages, newest first, back to FIRST_SEASON."""
    for number in range(1, 100):
        page = get_page(f'{ur.BASE}/{slug}/results?page={number}')
        if page is None or f'- Results |' not in page:
            return
        events = ur.parse_list(page, now)
        yield from events
        if (f'results?page={number + 1}"' not in page
                or events and events[-1]['date'] < f'{FIRST_SEASON}-08-01'):
            return


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--json-dir', type=Path, default=Path('json'))
    args = parser.parse_args()

    files = {}
    for path in sorted(args.json_dir.glob('championship-*.json')):
        if int(path.stem.split('-')[1]) >= FIRST_SEASON:
            files[path] = load_matches(path)
    wanted = {m[s]['team'] for ms in files.values() for m in ms for s in ('home', 'away')}

    now = datetime.now(timezone.utc)
    events, queue, seen, clubs = {}, list(SEEDS), set(), set()
    while queue:
        slug = queue.pop(0)
        if slug in seen:
            continue
        seen.add(slug)
        found = list(club_results(slug, now))
        print(f'{slug}: {len(found)} matches', flush=True)
        opponents = {}
        for e in found:
            e['home'], e['away'] = (ALIASES.get(e[s], e[s]) for s in ('home', 'away'))
            events[e['id']] = e
            for side in ('home', 'away'):
                opponents.setdefault(e[side], e['url'])
        # learn the slugs of Championship clubs not yet visited from a match page
        for team in sorted((set(opponents) & wanted) - clubs):
            page = get_page(opponents[team]) or ''
            links = set(re.findall(r'href="/([a-z0-9-]+)"', page)) - {'league', 'privacy', 'team'}
            queue += [s for s in links if s not in seen and not re.search(r'\d{4}', s)]
            clubs.add(team)
    print(f'{len(events)} distinct matches on club pages', flush=True)

    source = ur.Source('2025-2026', args.json_dir)
    for path, matches in files.items():
        stats = collections.Counter()
        for m in matches:
            home, away = m['home'], m['away']
            if m.get('status') == 'void' or home.get('score') is None:
                continue
            if home.get('lineup') and away.get('lineup') and _has_events(m):
                stats['complete'] += 1
                continue
            near = [e for e in events.values() if _same_fixture(m, e)]
            same = [e for e in near if same_team(home['team'], e['home']) and same_team(away['team'], e['away'])
                    and (e['home_score'], e['away_score']) == (home['score'], away['score'])]
            if len(same) != 1:
                stats['score_differs' if near else 'not_found'] += 1
                continue
            detail = source.detail(same[0], m)
            if detail is None:
                stats['no_page'] += 1
                continue
            if _apply_detail(m, detail, stats, source.name):
                stats['changed'] += 1
        if stats['changed'] and not args.dry_run:
            save_matches(path, matches)
        print(path.stem, dict(stats), flush=True)


if __name__ == '__main__':
    main()
