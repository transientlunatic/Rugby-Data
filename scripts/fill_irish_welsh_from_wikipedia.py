#!/usr/bin/env python3
"""Irish Interprovincial Championship (1946-47 to 2001-02), Welsh Premier
Division (1998-99) and Welsh-Scottish League (1999-2000 to 2001-02) from Wikipedia.

    python scripts/fill_irish_welsh_from_wikipedia.py [--write] [--cache DIR]

One file per competition and season. Provinces and professional sides are stored
under their current names, with the name they played under in ``played_as``.
Welsh clubs are stored as clubs: none is linked to a region. A match already held
in another file (the Celtic League counted towards both competitions in 2001-02)
is not written again.
"""

import argparse
import collections
import datetime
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
from fill_scottish_districts_from_wikipedia import fields, plain, scorers, values  # noqa: E402
from rugby.scrapers.six_nations import parse_rugbybox  # noqa: E402
from rugby.scrapers.wikipedia_tests import POSITIONS, rugbyboxes, tidy_box  # noqa: E402
from rugby.team_names import canonical_team_name  # noqa: E402

IRISH = 'IRFU Interprovincial Championship'
PAGES = {  # title: file prefix
    IRISH: 'irish-interprovincial',
    '1998–99 Welsh Premier Division': 'welsh-premier-division',
    '1999–2000 Welsh-Scottish League': 'welsh-scottish-league',
    '2000–01 Welsh-Scottish League': 'welsh-scottish-league',
    '2001–02 Welsh-Scottish League': 'welsh-scottish-league',
}
NAMES = {
    'Leinster': 'Leinster Rugby', 'Munster': 'Munster Rugby', 'Ulster': 'Ulster Rugby',
    'Connacht': 'Connacht Rugby', 'Exiles': 'Irish Exiles',
    'Edinburgh Reivers': 'Edinburgh Rugby', 'Edinburgh': 'Edinburgh Rugby',
    'Glasgow Caledonians': 'Glasgow Warriors', 'Glasgow': 'Glasgow Warriors',
    'Cardiff': 'Cardiff Rugby',
}


def team(name: str) -> str:
    name = re.sub(r'\s+RFC$', '', name)
    return NAMES.get(name) or canonical_team_name(name)


def season_of(date: str) -> int:
    day = datetime.date.fromisoformat(date[:10])
    return day.year if day.month >= 8 else day.year - 1


def player(name: str, number: int, on: list) -> dict:
    entry = {'name': name, 'on': on, 'off': [], 'reds': [], 'yellows': []}
    if number <= 15:
        entry['position'] = POSITIONS[number - 1]
    return entry


def lineup(text: str) -> dict:
    """A numbered starting fifteen, then any replacements. A replacement has an
    ``on`` minute only where the page gives one, and ``on_unknown`` otherwise. Empty unless all 15 are there."""
    text = text.split('|lineup')[0]  # an empty field runs on into the next
    text = plain(re.sub(r'<br\s*/?>', ' ', text)).replace("'''", '')
    text = re.sub(r'\b([A-Z]), (?=[A-Z])', r'\1. ', text)  # "J, Fitzgerald"
    starters, *bench = re.split(r'(?i)\b(replacements?|unused(?: replacements?)?|subs?)\s*:', text)
    side = {}
    for number, name in re.findall(r'(?<![\w,(])(\d{1,2})\s*\.\s*([^,(\d\n]+?)\s*(?=\(|,|\d{1,2}\s*\.|\.\s*$|$)', starters):
        number, name = int(number), name.strip(' .')
        if 1 <= number <= 15 and name:
            side.setdefault(str(number), player(name, number, [0]))
    if len(side) != 15:
        return {}
    number = 16
    for label, names in zip(bench[::2], bench[1::2]):
        for entry in re.findall(r'[^,()\n]+(?:\([^)]*\))?', names):
            name = re.sub(r'\(.*|\s+for\s.*', '', entry).strip(' .')
            if not re.search(r'[A-Za-z]{2}', name):
                continue
            change = re.search(r'\bfor\s+([^,)]+?),?\s+(\d+)', entry)
            came_on = [int(change[2])] if change and not label.lower().startswith('unused') else []
            if came_on:
                out = [p for p in side.values() if p['name'].split()[-1].lower() == change[1].split()[-1].lower()]
                if len(out) == 1:
                    out[0]['off'] += came_on
            side[str(number)] = player(name, number, came_on)
            if not came_on and not label.lower().startswith('unused'):
                side[str(number)]['on_unknown'] = True  # came on, minute not given
            number += 1
    return side


def page_matches(title: str, text: str):
    text = re.sub(r'<!--.*?-->', '', text, flags=re.S)
    matches, skipped = [], []
    for typo, date in (('29 October 194\n', '29 October 1964\n'), ('8 November 19080', '8 November 1980')):
        text = text.replace(typo, date)  # typos on the Irish page
    for raw in map(tidy_box, rugbyboxes(text)):
        box = fields(raw)
        parsed = parse_rugbybox(raw) or {}
        names = [plain(box.get(side, '')) for side in ('home', 'away')]
        score = re.search(r'(\d+)\s*(?:–|&ndash;|-|—)\s*(\d+)', box.get('score', ''))
        if not score or not parsed.get('date') or not all(names):
            skipped.append((parsed.get('date'), *names, box.get('score', '')))
            continue
        # Dated 2 November 1968 on the page, when both sides were playing each other
        # elsewhere; the league tables put it in 1969-70, so its date is unknown.
        if (parsed['date'][:10], *names, score[0]) == ('1968-11-02', 'Leinster', 'Connacht', '26-6'):
            skipped.append((None, *names, score[0]))
            continue
        match = {'date': parsed['date']}
        lineups = [box.get('lineup1', ''), box.get('lineup2', '')]
        for i, side in enumerate(('home', 'away')):
            points = int(score[i + 1])
            events = scorers(box, i + 1)
            if sum(values(season_of(match['date']))[e['type']] for e in events) != points:
                events = []
            # Each line-up is headed by its team, not always in home, away order
            named = [x for x in lineups if re.match(rf"[\s'\[]*(?:[^\]\n|]*\|)?{re.escape(names[i])}", x)]
            match[side] = {'team': team(names[i]), 'played_as': re.sub(r'\s+RFC$', '', names[i]),
                           'score': points, 'lineup': lineup(named[0]) if named else {}, 'scores': events}
        for key in ('stadium', 'referee', 'attendance'):
            value = plain(box.get(key, ''))
            if value:
                digits = value.replace(',', '')
                match[key] = int(digits) if key == 'attendance' and digits.isdigit() else value
        match['source'] = 'https://en.wikipedia.org/wiki/' + quote(title.replace(' ', '_'))
        matches.append(match)
    return matches, skipped


def held(prefixes):
    """``{(home, away): [dates]}`` for matches in every other competition's files."""
    found = collections.defaultdict(list)
    for path in (ROOT / 'json').glob('*.json'):
        if path.name.startswith(tuple(prefixes)):
            continue
        data = json.loads(path.read_text())
        for m in data if isinstance(data, list) else []:
            try:
                pair = tuple(canonical_team_name(m[s]['team']) for s in ('home', 'away'))
                found[pair].append(datetime.date.fromisoformat(str(m['date'])[:10]))
            except (KeyError, TypeError, ValueError):
                continue
    return found


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write', action='store_true')
    parser.add_argument('--cache', type=Path, help='directory of saved wikitext, one <Page_title>.txt each')
    args = parser.parse_args()
    existing = held(set(PAGES.values()))
    files, totals = collections.defaultdict(list), collections.Counter()
    for title, prefix in PAGES.items():
        cached = args.cache / f"{title.replace(' ', '_')}.txt" if args.cache else None
        if cached and cached.exists():
            text = cached.read_text()
        else:
            text = fetch_wikitext(title)
            if cached:
                cached.write_text(text)
            time.sleep(7)
        matches, skipped = page_matches(title, text)
        for row in skipped:
            print(prefix, 'skipped', row)
        for match in matches:
            day = datetime.date.fromisoformat(match['date'][:10])
            pair = (match['home']['team'], match['away']['team'])
            if any(abs((day - other).days) <= 3 for other in existing[pair]):
                totals[f'{prefix}: already held'] += 1
                continue
            existing[pair].append(day)
            files[prefix, season_of(match['date'])].append(match)
            totals[f'{prefix}: matches'] += 1
            totals[f'{prefix}: line-ups'] += sum(bool(match[s]['lineup']) for s in ('home', 'away'))
            totals[f'{prefix}: scorers'] += sum(bool(match[s]['scores']) for s in ('home', 'away'))
    for (prefix, season), matches in sorted(files.items()):
        if args.write:
            matches.sort(key=lambda m: m['date'])
            path = ROOT / 'json' / f'{prefix}-{season}-{season + 1}.json'
            path.write_text(json.dumps(matches, indent=2, ensure_ascii=False) + '\n')
    for key, count in sorted(totals.items()):
        print(key, count)


if __name__ == '__main__':
    main()
