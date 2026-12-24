"""Fill international fixtures, lineups and scorers from Wikipedia pages.

    python scripts/fill_internationals_from_wikipedia.py six-nations 2016 "2016 Six Nations Championship"
    python scripts/fill_internationals_from_wikipedia.py end-of-year-internationals 2016 \\
        "2016 end-of-year rugby union internationals" --move-from-historical
    python scripts/fill_internationals_from_wikipedia.py mid-year-internationals 2026-2027 \\
        "2026 Nations Championship Southern Hemisphere Series" --since 2026-06-01 --until 2026-09-01

For every ``{{rugbybox}}`` on the page (found by matching braces, so boxes the
standard extractor misses are kept) the lineups that follow it are read as well.

* A match the file already has (same two teams, within a day) is *filled in*:
  lineups and scoring events are copied over only where the file has none.
  Differing scores are reported, never changed.
* A match the file lacks is added, tagged ``"source": "wikipedia"``.
* ``--move-from-historical`` first removes the same fixture from
  ``historical-internationals-1871-2020.json`` (scores only), so a match is
  never held in two files.

Pages are read with ``index.php?action=raw`` and retried with back-off, since
Wikipedia answers shared addresses with HTTP 429. ``--wikitext`` reads saved copies.
"""

import argparse
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'scripts'))

from fill_from_wikipedia import fetch_wikitext, rugbyboxes, same_fixture  # noqa: E402
from rugby.espn_sync import load_matches, resolve_team  # noqa: E402
from rugby.scrapers.six_nations import (extract_lineups_from_match_section, parse_rugbybox,  # noqa: E402
                                        transform_to_standard_format)
from rugby.team_names import normalise_match_teams  # noqa: E402

HISTORICAL = ROOT / 'json' / 'historical-internationals-1871-2020.json'


def boxes_with_lineups(wikitext: str):
    """Yield (box, text after it up to the next box or heading)."""
    spans = []
    for box in rugbyboxes(wikitext):
        start = wikitext.index(box)
        spans.append((start, start + len(box), box))
    for i, (_, end, box) in enumerate(spans):
        stop = spans[i + 1][0] if i + 1 < len(spans) else len(wikitext)
        after = wikitext[end:stop]
        heading = re.search(r'^=+[^=\n]+=+\s*$', after, re.M)
        yield box, after[:heading.start()] if heading else after


# Tour fixtures against club, provincial and invitation sides are not Tests.
NOT_A_TEST = re.compile(r'\bXV\b|Barbarians|Rugby$|Invitation|Club|Charr[uú]as|Sudam[eé]rica|Provincial|Select', re.I)


def wiki_matches(wikitext: str, since: str = None, until: str = None):
    out = []
    for box, after in boxes_with_lineups(wikitext):
        parsed = parse_rugbybox(box)
        if not parsed:
            continue
        home = away = None
        if after.strip():
            home, away = extract_lineups_from_match_section(after)
        m = normalise_match_teams(transform_to_standard_format(parsed, home, away))
        date = str(m.get('date', ''))[:10]
        if m['home'].get('score') is None or not date[:4].isdigit():
            continue
        if NOT_A_TEST.search(m['home']['team']) or NOT_A_TEST.search(m['away']['team']):
            continue
        if (since and date < since) or (until and date > until):
            continue
        for side in ('home', 'away'):
            m[side].setdefault('scores', [])
            m[side].setdefault('lineup', {})
        out.append(m)
    return out


def merge(twin: dict, w: dict) -> bool:
    """Copy lineup and scoring events from ``w`` into ``twin`` where it has none."""
    flipped = not (twin['home']['team'] == w['home']['team'])
    changed = False
    for side in ('home', 'away'):
        src = w[('away' if side == 'home' else 'home') if flipped else side]
        dst = twin[side]
        for key in ('lineup', 'scores'):
            if src.get(key) and not dst.get(key):
                dst[key] = src[key]
                changed = True
    for key in ('stadium', 'attendance', 'referee'):
        if w.get(key) and not twin.get(key):
            twin[key] = w[key]
            changed = True
    return changed


def write(path: Path, matches: list) -> None:
    """Write with the indent the file already uses, so the diff shows only what changed."""
    indent = 1 if path.exists() and path.read_text()[:4] == '[\n {' else 2
    matches.sort(key=lambda m: str(m.get('date') or ''))
    path.write_text(json.dumps(matches, indent=indent))


def fetch_page(title: str) -> str:
    """Wikitext of a page, following a redirect, with a pause to stay under the rate limit."""
    time.sleep(3)
    text = fetch_wikitext(title)
    redirect = re.match(r'\s*#REDIRECT\s*\[\[([^\]#|]+)', text, re.I)
    return fetch_wikitext(redirect.group(1)) if redirect else text


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('prefix')
    ap.add_argument('season')
    ap.add_argument('titles', nargs='+', help='Wikipedia page titles (or saved files with --wikitext)')
    ap.add_argument('--wikitext', action='store_true', help='titles are paths to saved wikitext')
    ap.add_argument('--since')
    ap.add_argument('--until')
    ap.add_argument('--move-from-historical', action='store_true')
    ap.add_argument('--no-add', action='store_true', help='only fill matches the file already has')
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()

    path = ROOT / 'json' / f'{args.prefix}-{args.season}.json'
    ours = load_matches(path) or []
    historical = load_matches(HISTORICAL) if args.move_from_historical else []
    known = sorted({m[s]['team'] for m in ours for s in ('home', 'away')})

    added, filled, differ, moved = [], 0, [], 0
    for title in args.titles:
        text = Path(title).read_text() if args.wikitext else fetch_page(title)
        for w in wiki_matches(text, args.since, args.until):
            for side in ('home', 'away'):
                w[side]['team'] = resolve_team(w[side]['team'], known)
            twin = next((m for m in ours if same_fixture(m, w)), None)
            if twin is None and args.no_add:
                continue
            if twin is None:
                old = next((m for m in historical if same_fixture(m, w)), None)
                if old is not None:
                    historical.remove(old)
                    moved += 1
                w['source'] = 'wikipedia'
                ours.append(w)
                added.append(w)
                known = sorted(set(known) | {w['home']['team'], w['away']['team']})
                continue
            if {twin['home'].get('score'), twin['away'].get('score')} != {w['home']['score'], w['away']['score']}:
                differ.append((str(w['date'])[:10], w['home']['team'], w['away']['team'],
                               (twin['home'].get('score'), twin['away'].get('score')),
                               (w['home']['score'], w['away']['score'])))
            filled += merge(twin, w)

    ours.sort(key=lambda m: str(m['date']))
    print(f'{path.name}: {len(added)} added ({moved} moved from historical), {filled} filled in, '
          f'{sum(1 for m in ours if m["home"].get("lineup"))}/{len(ours)} with lineups')
    for d in differ:
        print('  score differs (ours, Wikipedia):', d)
    if not args.dry_run and (added or filled):
        write(path, ours)
        if moved:
            write(HISTORICAL, historical)


if __name__ == '__main__':
    main()
