"""Major League Rugby results and scorers from Wikipedia's season pages.

ESPN has few line-ups and timelines for this league, but almost every
``{{rugbybox}}`` on Wikipedia names its scorers. Matches already on file are
completed and missing ones added; nothing is removed. A side's scorers are kept
only when they add up to its score. 2024's regular season is on a separate
"List of ... matches" page.
"""
import calendar
import collections
import re
from datetime import datetime
from typing import Optional
from urllib.parse import quote

from ..team_names import canonical_team_name
from .common import get_page
from .six_nations import _parse_rugbybox_params, parse_date_string
from .wikipedia_tests import _one_parameter_per_line, rugbyboxes

PREFIX = 'major-league-rugby'
YEARS = range(2018, 2027)
PAGES = {2024: ['2024 Major League Rugby season', 'List of 2024 Major League Rugby matches']}
# The 2020 season stopped on 8 March; what follows on the page was never played,
# or was played online.
LAST_PLAYED = {2020: '2020-03-08'}
NOT_MLR = {'South China Tigers'}
# names canonical_team_name doesn't cover
CLUBS = {'RUNY': 'Rugby New York', 'RFC LA': 'RFC Los Angeles', 'Los Angeles Giltinis': 'LA Giltinis', 'Anthem RC': 'Anthem Rugby Carolina'}
FIELDS = (('try', 'Try', 5), ('con', 'Conversion', 2), ('pen', 'Penalty', 3), ('drop', 'Drop goal', 3))

LINK = re.compile(r'\[\[(?:([^\]|]*)\|)?([^\]]*)\]\]')
# outside brackets, a scorer's line holds only a name and minutes; the
# apostrophe is often left off
MINUTE = re.compile(r"(\d+)(?:\s*\+\s*(\d+))?")


def pages(year: int) -> list:
    return PAGES.get(year, [f'{year} Major League Rugby season'])


def fetch_wikitext(title: str) -> Optional[str]:
    return get_page(f'https://en.wikipedia.org/w/index.php?title={quote(title)}&action=raw')


def display(text: str) -> str:
    """Wiki markup to the words it shows."""
    text = re.sub(r'<ref[^>]*/>|<ref.*?</ref>|<!--.*?-->', '', text, flags=re.S)
    text = re.sub(r'\[\[(?:File|Image):[^\]]*\]\]|\{\{[^{}]*\}\}', '', text)
    return LINK.sub(lambda m: m[2], text).replace("'''", '').replace("''", '')


def club(text: str) -> str:
    name = re.sub(r'#\s*\d|\(\s*(?:\d\s*)?(?:BP|TBP|LBP)(?:\s*\d)?\s*\)|\b\d\s*BP\b', '', display(text)).strip()
    return canonical_team_name(CLUBS.get(name, name))


def scorer(entry: str) -> str:
    """The player named in one line of a scorers' list: the linked article's
    title where it is a fuller form of the words shown."""
    link = LINK.search(entry)
    if link and link[1]:
        title = re.sub(r'\s*\(.*\)$', '', link[1]).strip()
        shown = link[2].strip()
        if title.split() and shown.split() and title.split()[-1] == shown.split()[-1]:
            return title
    text = display(entry)
    return re.split(r'\(|\d|:', text)[0].strip(' ,;-–')


def events(value: str, kind: str, points: int) -> list:
    out = []
    value = re.sub(r'\{\{(?:nowrap|nobr)\|(.*?)\}\}', r'\1', value, flags=re.I | re.S)
    for entry in re.split(r'<\s*/?\s*br\s*/?\s*>|\n\s*\*?', value):
        entry = entry.strip()
        minutes = [int(m[1]) + int(m[2] or 0) for m in MINUTE.finditer(re.sub(r'\([^)]*\)', '', display(entry)))]
        if not minutes:
            continue
        shown = re.split(r'\(|\d|:', display(entry))[0].strip(' ,;-–')
        name = shown if re.fullmatch(r'(?i)penalty( try)?', shown) else scorer(entry)
        if re.search(r'automatic', name, re.I):       # the conversion of a penalty try
            out += [{'minute': m, 'type': 'Automatic', 'player': None, 'value': 2} for m in minutes]
            continue
        if re.fullmatch(r'(?i)penalty( try)?', name):
            if kind == 'Try':
                out += [{'minute': m, 'type': 'Penalty Try', 'player': None, 'value': 7} for m in minutes]
            continue
        if name:
            out += [{'minute': m, 'type': kind, 'player': name, 'value': points} for m in minutes]
    return out


def side_events(params: dict, n: str, score: int) -> list:
    """One side's scoring, or [] if it doesn't add up to ``score``."""
    out = []
    for field, kind, points in FIELDS:
        out += events(params.get(field + n, ''), kind, points)
    # "Automatic conversion" marks a penalty try, sometimes written under the
    # name of the player who would have scored.
    for con in [e for e in out if e['type'] == 'Automatic']:
        out.remove(con)
        if any(e['type'] == 'Penalty Try' and abs(e['minute'] - con['minute']) <= 2 for e in out):
            continue
        near = [e for e in out if e['type'] == 'Try' and abs(e['minute'] - con['minute']) <= 2]
        if near:
            near[0].update(type='Penalty Try', player=None, value=7)
    total = sum(e['value'] for e in out)
    # "Penalty try" also listed in the conversions leaves nothing to add; pages
    # from before the automatic seven record it as five plus a conversion.
    if total != score:
        tries = [e for e in out if e['type'] == 'Penalty Try']
        if tries and total - 2 * len(tries) == score:
            for e in tries:
                e['value'] = 5
            total = score
    return sorted(out, key=lambda e: e['minute']) if total == score else []


def venue(value: str):
    return re.sub(r'\s+', ' ', display(value)).strip(' ,') or None


def _date(text: str, year: int):
    """"Jan 26", "July 20, 2024", "2 March" or "2018-07-08" as an ISO date."""
    iso = re.search(r'\d{4}-\d\d-\d\d', text)
    if iso:
        return iso[0]
    us = re.search(r'([A-Z][a-z]{2,})\.? (\d{1,2})(?:, (\d{4}))?\s*$', text)
    if us:
        day, word, year = us[2], us[1], us[3] or year
    else:
        uk = re.search(r'(\d{1,2}) ([A-Z][a-z]{2,})(?:,? (\d{4}))?', text)
        if not uk:
            return None
        day, word, year = uk[1], uk[2], uk[3] or year
    month = next((name for name in calendar.month_name[1:] if name.startswith(word[:3])), word)
    return parse_date_string(f'{day} {month} {year}')


def parse_page(text: str, year: int, source: str) -> list:
    out = []
    for box in rugbyboxes(text):
        box = box.replace('&ndash;', '–')
        p = _parse_rugbybox_params(_one_parameter_per_line(box))
        score = re.search(r'(\d+)\s*[–—−-]\s*(\d+)', display(p.get('score', '')))
        date = re.sub(r'\(.*?\)', '', display(p.get('date', ''))).strip()
        day = _date(date, year)
        home, away = club(p.get('home') or p.get('team1') or ''), club(p.get('away') or p.get('team2') or '')
        if not (score and day and home and away) or {home, away} & NOT_MLR or day > LAST_PLAYED.get(year, '9999'):
            continue
        clock = re.search(r'(\d{1,2}):(\d\d)', display(p.get('time', '')))
        match = {'date': f'{day}T{int(clock[1]):02d}:{clock[2]}:00' if clock else day}
        for side, n, team, points in (('home', '1', home, int(score[1])), ('away', '2', away, int(score[2]))):
            match[side] = {'team': team, 'score': points, 'scores': side_events(p, n, points), 'lineup': {}}
        attendance = re.search(r'\d[\d,]*', display(p.get('attendance', '')))
        match.update({k: v for k, v in (
            ('stadium', venue(p.get('stadium', ''))),
            ('attendance', int(attendance[0].replace(',', '')) if attendance else None),
            ('referee', venue(display(p.get('referee', '')).strip().split('\n')[0].split('(')[0]))) if v})
        match['source'] = 'https://en.wikipedia.org/wiki/' + source.replace(' ', '_')
        out.append(match)
    return out


def _day(m: dict) -> datetime:
    return datetime.strptime(str(m['date'])[:10], '%Y-%m-%d')


def find(match: dict, held: list):
    """Our record of ``match``: the same clubs and score, within a few days,
    either way round (finals are often at neutral grounds)."""
    def result(m):
        return {(m[s]['team'], m[s]['score']) for s in ('home', 'away')}
    near = [m for m in held if result(m) == result(match) and abs((_day(m) - _day(match)).days) <= 3]
    return min(near, key=lambda m: abs((_day(m) - _day(match)).days)) if near else None


def _met(match: dict, held: list) -> bool:
    """Whether these clubs are already down to play within a few days."""
    clubs = {match[s]['team'] for s in ('home', 'away')}
    return any(clubs == {m[s]['team'] for s in ('home', 'away')} and abs((_day(m) - _day(match)).days) <= 3
               for m in held)


def merge(held: list, found: list, strict: bool = False) -> dict:
    stats = {'added': 0, 'scorers': 0}
    taken = set()
    for new in found:
        old = find(new, [m for m in held if id(m) not in taken])
        if old is None:
            # ``strict``: a result that disagrees with ours is not another match
            if strict and _met(new, held):
                continue
            held.append(new)
            taken.add(id(new))
            stats['added'] += 1
            stats['scorers'] += any(new[s]['scores'] for s in ('home', 'away'))
            continue
        taken.add(id(old))
        gained = False
        for side in ('home', 'away'):
            theirs = next(new[s] for s in ('home', 'away') if new[s]['team'] == old[side]['team'])
            if old[side].get('score') != theirs['score']:
                continue
            if theirs['scores'] and sum(e.get('value') or 0 for e in old[side].get('scores') or []) != old[side]['score']:
                old[side]['scores'] = theirs['scores']
                gained = True
        stats['scorers'] += gained
        for key in ('stadium', 'referee', 'attendance'):
            if new.get(key) and (not old.get(key) or '|' in str(old[key])):
                old[key] = new[key]
    for m in held:      # "2018-04-21T3:00:00"
        m['date'] = re.sub(r'T(\d):', r'T0\1:', m['date'])
    return stats


def full_names(seasons: dict) -> int:
    """Give a scorer written by surname alone the one full name with that
    surname at the same club in that season or the one either side."""
    names = collections.defaultdict(set)          # (club, year) -> full names
    for year, held in seasons.items():
        for m in held:
            for side in ('home', 'away'):
                seen = [e.get('player') for e in m[side].get('scores') or []]
                seen += [p['name'] for p in (m[side].get('lineup') or {}).values()]
                names[m[side]['team'], year].update(n for n in seen if n and len(n.split()) > 1)
    renamed = 0
    for year, held in seasons.items():
        for m in held:
            for side in ('home', 'away'):
                for e in m[side].get('scores') or []:
                    short = e.get('player')
                    if not short or len(short.split()) > 1:
                        continue
                    for years in ((year,), (year - 1, year, year + 1)):
                        found = {n for y in years for n in names.get((m[side]['team'], y), ())
                                 if n.split()[-1] == short}
                        if found:
                            break
                    if len(found) == 1:
                        e['player'] = found.pop()
                        renamed += 1
    return renamed


def add_scorers(season: str, matches: list) -> int:
    """For the weekly update: put a season's scorers from Wikipedia onto
    ``matches`` (ESPN rarely has this league's), adding any match ESPN lacks.
    Returns how many matches gained something."""
    year = int(season.split('-')[0])
    found = []
    for title in pages(year):
        text = fetch_wikitext(title)
        if text:
            found += parse_page(text, year, title)
    played = [m for m in matches if m['home'].get('score') is not None]
    known = {id(m) for m in matches}
    stats = merge(played, found, strict=True)
    matches.extend(m for m in played if id(m) not in known)
    full_names({year: matches})
    return stats['scorers'] + stats['added']
