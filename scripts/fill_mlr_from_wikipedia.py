"""Backfill Major League Rugby from Wikipedia (see ``rugby/scrapers/mlr.py``).

    python scripts/fill_mlr_from_wikipedia.py [--cache DIR] [--dry-run] [YEAR ...]
"""
import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from rugby.scrapers.mlr import PREFIX, YEARS, fetch_wikitext, full_names, merge, pages, parse_page  # noqa: E402


def wikitext(title: str, cache: Path) -> str:
    path = cache / (title.replace(' ', '_') + '.txt')
    if not path.exists():
        time.sleep(15)        # Wikipedia answers bursts with 429
        text = fetch_wikitext(title)
        if text is None:
            raise SystemExit(f'could not fetch {title}')
        path.write_text(text)
    return path.read_text()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('years', nargs='*', type=int)
    ap.add_argument('--cache', type=Path, default=Path('/tmp/mlr-wikipedia'))
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()
    args.cache.mkdir(parents=True, exist_ok=True)
    seasons = {}
    for year in args.years or YEARS:
        path = ROOT / 'json' / f'{PREFIX}-{year}-{year + 1}.json'
        held = json.loads(path.read_text()) if path.exists() else []
        before = len(held)
        found = [m for title in pages(year) for m in parse_page(wikitext(title, args.cache), year, title)]
        stats = merge(held, found)
        held.sort(key=lambda m: m['date'])
        seasons[year] = held
        sides = [m[s] for m in held for s in ('home', 'away')]
        print(year, f'on Wikipedia {len(found)}, held {before} -> {len(held)}, {stats}, '
              f'sides with complete scoring {sum(bool(s["scores"]) or s["score"] == 0 for s in sides)}/{len(sides)}')
    print('surnames given a full name:', full_names(seasons))
    if not args.dry_run:
        for year, held in seasons.items():
            (ROOT / 'json' / f'{PREFIX}-{year}-{year + 1}.json').write_text(json.dumps(held, indent=2))


if __name__ == '__main__':
    main()
