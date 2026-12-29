#!/usr/bin/env python3
"""Scottish Inter-District Championship (1953-54 to 1999-2000) from Wikipedia.

    python scripts/fill_scottish_districts_from_wikipedia.py [--write] [--cache DIR]

One file per season, ``json/scottish-inter-district-YYYY-YYYY.json``. A district
is stored under the name of the professional side or lineage it became (see
``DISTRICTS``), with the name it played under in ``played_as``, so that strength
estimates carry across. Only championship matches with both a score and a date
are kept. Scorers are kept for a side only when they add up to its score.
"""

import argparse
import collections
import json
import re
import sys
import time
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'scripts'))

from fill_from_wikipedia import fetch_wikitext  # noqa: E402
from rugby.scrapers.wikipedia_tests import rugbyboxes, tidy_box  # noqa: E402
from rugby.scrapers.six_nations import parse_rugbybox  # noqa: E402

FIRST, LAST = 1953, 1999
DISTRICTS = [
    (r'edinburgh( district| reivers)?', 'Edinburgh Rugby'),
    (r'glasgow( district| caledonians)?', 'Glasgow Warriors'),
    (r'south( of scotland( district)?)?|border reivers|borders', 'Borders'),
    (r'north( and midlands| of scotland district)?|caledonian? reds', 'Caledonia Reds'),
    (r'anglo[- ]scots|(scottish )?exiles', 'Scottish Exiles'),
    (r"(sru )?president'?s'? xv", "SRU President's XV"),
]


def district(name: str) -> str:
    for pattern, canonical in DISTRICTS:
        if re.fullmatch(pattern, name, re.I):
            return canonical
    raise KeyError(name)


def title(year: int) -> str:
    end = '2000' if year == 1999 else f'{(year + 1) % 100:02d}'
    return f'{year}–{end} Scottish Inter-District Championship'


def plain(text: str) -> str:
    text = re.sub(r'<ref[^>]*/>|<ref.*?</ref>|<ref.*', '', text, flags=re.S)
    text = re.sub(r'\{\{[^{}]*\}\}', '', text)
    text = re.sub(r'\[\[(?:[^\]|]*\|)?([^\]|]*)\]\]', r'\1', text)
    return text.replace("''", '').strip(' |\n')


def fields(box: str) -> dict:
    found = re.findall(r'\n\|[ \t]*(\w+)[ \t]*=(.*?)(?=\n\|[ \t]*\w+[ \t]*=|\}\}\s*$)', box, re.S)
    return {k: v.strip(' |\n') for k, v in found}


def championship_boxes(text: str):
    """Rugbyboxes in the Results section, before friendlies and trial matches."""
    text = re.sub(r'<!--.*?-->', '', text, flags=re.S)
    start = re.search(r'==\s*Results\s*==', text)
    if not start:
        return []
    part = re.split(r'\n==[^=\n]*(?:outwith|trial|references|international|external)[^=\n]*==',
                    text[start.end():], flags=re.I)[0]
    return [tidy_box(box) for box in rugbyboxes(part)]


def values(season: int) -> dict:
    """Points for each kind of score in the season starting in ``season``."""
    tries = 3 if season < 1971 else 4 if season < 1992 else 5
    return {'Try': tries, 'Penalty Try': tries, 'Conversion': 2, 'Penalty': 3,
            'Drop goal': 3, 'Goal from Mark': 3}


def scorers(box: dict, side: int) -> list:
    events = []
    for key, kind in (('try', 'Try'), ('con', 'Conversion'), ('pen', 'Penalty'),
                      ('drop', 'Drop goal'), ('gfm', 'Goal from Mark')):
        for entry in re.split(r'<br\s*/?>', box.get(f'{key}{side}', '')):
            entry = plain(entry)
            count = re.search(r'\s*(?:\(x?\s*(\d)\)|[x×]\s*(\d))$', entry)
            name = (entry[:count.start()] if count else entry).strip(' ?')
            if not name:
                continue
            actual = 'Penalty Try' if name.lower() == 'penalty try' else kind
            for _ in range(int(count[1] or count[2]) if count else 1):
                events.append({'minute': 0, 'type': actual, 'player': name})
    return events


def season_matches(year: int, text: str):
    matches, skipped = [], []
    for raw in championship_boxes(text):
        box = fields(raw)
        parsed = parse_rugbybox(raw) or {}
        names = [plain(box.get(side, '')) for side in ('home', 'away')]
        score = re.search(r'(\d+)\s*(?:–|&ndash;|-|—)\s*(\d+)', box.get('score', ''))
        if not score or not parsed.get('date'):
            skipped.append((parsed.get('date'), *names, score[0] if score else None))
            continue
        match = {'date': parsed['date']}
        for i, side in enumerate(('home', 'away')):
            points = int(score[i + 1])
            events = scorers(box, i + 1)
            if sum(values(year)[e['type']] for e in events) != points:
                events = []
            match[side] = {'team': district(names[i]), 'played_as': names[i], 'score': points,
                           'lineup': {}, 'scores': events}
        for key in ('stadium', 'referee', 'attendance'):
            value = plain(box.get(key, ''))
            if value:
                match[key] = int(value.replace(',', '')) if key == 'attendance' and value.replace(',', '').isdigit() else value
        match['source'] = 'https://en.wikipedia.org/wiki/' + quote(title(year).replace(' ', '_'))
        matches.append(match)
    return sorted(matches, key=lambda m: m['date']), skipped


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write', action='store_true')
    parser.add_argument('--cache', type=Path, help='directory of saved wikitext, one <year>.txt per season')
    args = parser.parse_args()
    totals = collections.Counter()
    for year in range(FIRST, LAST + 1):
        cached = args.cache / f'{year}.txt' if args.cache else None
        if cached and cached.exists():
            text = cached.read_text()
        else:
            text = fetch_wikitext(title(year))
            if cached:
                cached.write_text(text)
            time.sleep(7)
        matches, skipped = season_matches(year, text)
        totals.update(matches=len(matches), skipped=len(skipped),
                      scorers=sum(bool(m[s]['scores']) for m in matches for s in ('home', 'away')))
        for row in skipped:
            print(year, 'skipped', row)
        if args.write and matches:
            path = ROOT / 'json' / f'scottish-inter-district-{year}-{year + 1}.json'
            path.write_text(json.dumps(matches, indent=2, ensure_ascii=False) + '\n')
    print(dict(totals))


if __name__ == '__main__':
    main()
