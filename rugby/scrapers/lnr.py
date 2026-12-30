"""Pro D2 from the French league's own site, prod2.lnr.fr.

The calendar has one page per round (date, kick-off time, score). A match's
page carries its timeline as JSON (tries with their conversions, penalties,
drop goals, cards, replacements) and its ``compositions`` page the 23s.
Missed kicks are not recorded.
"""

import html
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional
from zoneinfo import ZoneInfo

from .common import LINEUP_SIZE, NameBook, find_player, get_page, new_player, penalty_try, scoring, unique_lineup

BASE = 'https://prod2.lnr.fr'
PARIS = ZoneInfo('Europe/Paris')

# the site's club names -> ours
TEAMS = {
    'Aviron Bayonnais': 'Bayonne', 'LOU Rugby': 'Lyon', 'Périgueux': 'Perigueux', 'RC Massy Essonne': 'Massy',
    'RC Toulon': 'Toulon', 'Rouen Normandie Rugby': 'Rouen', 'Section Paloise': 'Pau',
    'Stade Rochelais': 'La Rochelle', 'US Carcassonnaise': 'Carcassonne',
    'Union Bordeaux-Bègles': 'Bordeaux-Begles',
    'AS Béziers Hérault': 'Beziers', 'Biarritz Olympique PB': 'Biarritz', 'CA Brive': 'Brive',
    'Colomiers Rugby': 'Colomiers', 'FC Grenoble Rugby': 'Grenoble', 'Oyonnax Rugby': 'Oyonnax',
    'RC Narbonnais': 'Narbonne', 'SU Agen': 'Agen', 'Soyaux-Angoulême XV': 'Soyaux Angouleme',
    'Stade Aurillacois': 'Aurillac', 'US Dax': 'Dax', 'US Montauban': 'Montauban', 'USON Nevers': 'Nevers',
    'Valence Romans': 'Valence-Romans', 'Provence Rugby': 'Provence', 'Nissa Rugby': 'Nissa Rugby',
    'RC Vannes': 'Vannes', 'Stade Montois Rugby': 'Mont-de-Marsan', 'US Carcassonne': 'Carcassonne',
    'USA Perpignan': 'Perpignan',
}
MONTHS = {'janvier': 1, 'février': 2, 'mars': 3, 'avril': 4, 'mai': 5, 'juin': 6, 'juillet': 7,
          'août': 8, 'septembre': 9, 'octobre': 10, 'novembre': 11, 'décembre': 12}
REGULAR_ROUNDS = 30


def _iso(local: datetime) -> str:
    return local.replace(tzinfo=PARIS).astimezone(ZoneInfo('UTC')).strftime('%Y-%m-%dT%H:%M:%S.000Z')


def _text(fragment: str) -> str:
    return ' '.join(html.unescape(re.sub(r'<[^>]+>', ' ', fragment)).split())


def round_slugs(page: str, season: str) -> List[str]:
    """The season's rounds in order, from a calendar page's round filter."""
    found = re.search(r":filter-list='([^']*)'", page)
    if not found:
        return []
    data = json.loads(html.unescape(found.group(1)))
    ids = [s['id'] for s in data.get('seasons', []) if s.get('name') == season]
    weeks = data.get('weeks') or {}
    return [w['slug'] for w in weeks.get(str(ids[0]), [])] if ids else []


def parse_calendar(page: str, season: str, rnd: Dict, today: str) -> List[dict]:
    """The matches on one round's calendar page. A match dated today or later
    with a score may still be being played, so isn't counted as finished."""
    start = int(season.split('-')[0])
    body = page[page.find('class="calendar-results__inner'):]
    events, day = [], None
    for part in re.split(r'(?=<div class="calendar-results__(?:fixture-date|line)\b)', body):
        date = re.match(r'<div class="calendar-results__fixture-date[^>]*>(.*?)</div>', part, re.S)
        if date:
            words = _text(date.group(1)).lower().split()
            if len(words) >= 3 and words[2] in MONTHS:
                month = MONTHS[words[2]]
                day = datetime(start if month >= 7 else start + 1, month, int(re.sub(r'\D', '', words[1])))
            continue
        link = re.search(rf"{BASE}/feuille-de-match/{season}/[\w-]+/(\d+)-[\w-]+", part)
        names = [_text(n) for n in re.findall(r'class="club-line__name[^"]*"\s*>(.*?)</a>', part, re.S)]
        if not (day and link and len(names) >= 2):
            continue
        text = _text(part)
        score = re.search(r'class="match-line__score"\s*>\s*(\d+)\s*-\s*(\d+)\s*<', part)
        time = re.search(r'\b(\d{1,2})h(\d{2})\b', text)
        completed = bool(score) and day.strftime('%Y-%m-%d') < today
        kickoff = day.replace(hour=int(time.group(1)), minute=int(time.group(2))) if time else None
        events.append({
            'id': link.group(1), 'url': link.group(0),
            'date': day.strftime('%Y-%m-%d'),
            # 00:00 UTC means "time unknown" to the sync
            'kickoff': _iso(kickoff) if kickoff else day.strftime('%Y-%m-%dT00:00:00.000Z'),
            'home': TEAMS.get(names[0], names[0]), 'away': TEAMS.get(names[1], names[1]),
            'home_score': int(score.group(1)) if completed else None,
            'away_score': int(score.group(2)) if completed else None,
            'completed': completed, 'venue': None, 'attendance': None, **rnd,
        })
    return events


def parse_timeline(page: str) -> Dict[str, list]:
    """The match page's JSON timelines: scores and cards, then replacements."""
    facts = re.search(r":game-facts='([^']*)'", page)
    out = {'facts': json.loads(html.unescape(facts.group(1))) if facts else [], 'subs': []}
    for items in re.findall(r'<vertical-timeline\s[^<>]*?:items="([^"]*)"', page):
        items = json.loads(html.unescape(items))
        if any(i.get('in') for i in items):     # typed Remplacement, Tactique, Blessure...
            out['subs'] = items
    return out


def parse_lineups(page: str, names: NameBook) -> Dict[str, dict]:
    """``{'home': lineup, 'away': lineup}`` from a compositions page. It lists
    one club's 23 and then the other's: the home side first, unless the page
    is marked ``visiting-first``."""
    players = re.findall(r'class="player-block__number">\s*(\d+)\s*</span>.*?class="player-block__name">(.*?)</p>',
                         page, re.S)
    sides: List[Dict[int, dict]] = [{}, {}]
    for number, name in players:
        number = int(number)
        side = 1 if number in sides[0] else 0
        if 1 <= number <= LINEUP_SIZE and number not in sides[side]:
            sides[side][number] = new_player(names(_text(name)), number)
    lineups = [{str(n): side[n] for n in sorted(side)} for side in sides]
    if 'line-up__classic--visiting-first' in page:
        lineups.reverse()
    if any(len(l) < 15 for l in lineups):
        return {}
    return {'home': unique_lineup(lineups[0]), 'away': unique_lineup(lineups[1])}


def _person(entry: Optional[dict], lineup: dict, names: NameBook) -> Optional[str]:
    if not entry:
        return None
    name = names(f"{entry.get('firstName', '')} {entry.get('lastName', '')}")
    player = find_player(lineup, name)
    if re.match(r'(?i)prenom[_ ]?\d', name):     # a placeholder, not a person
        return None
    return player['name'] if player else name


def build_detail(timeline: Dict[str, list], lineups: Dict[str, dict], names: NameBook) -> Dict[str, dict]:
    detail = {side: {'lineup': lineups.get(side) or {}, 'scores': []} for side in ('home', 'away')}
    minute = lambda e: int(e.get('minute') or 0) + int(e.get('additionalMinute') or 0)
    order = lambda e: (e.get('period') or 0, minute(e))
    for e in sorted(timeline['facts'], key=order):
        side = detail.get(e.get('club'))
        if side is None:
            continue
        kind, at = e.get('subtype'), minute(e)
        who = _person(e.get('player'), side['lineup'], names)
        if kind == 'Essai':
            side['scores'].append(scoring(at, 'Try', who, 5))
            if e.get('conversionPlayer'):
                side['scores'].append(scoring(at, 'Conversion',
                                              _person(e['conversionPlayer'], side['lineup'], names), 2))
        elif kind == 'Essai de pénalité':
            side['scores'] += penalty_try(at)
        elif kind == 'Pénalité':
            side['scores'].append(scoring(at, 'Penalty', who, 3))
        elif kind == 'Drop':
            side['scores'].append(scoring(at, 'Drop goal', who, 3))
        elif e.get('type') == 'Exclusion joueur':
            player = find_player(side['lineup'], who)
            if player:     # "Orange" is the 20-minute red card
                player['yellows' if kind == 'Jaune' else 'reds'].append(at)
    for e in sorted(timeline['subs'], key=minute):
        side = detail.get(e.get('club'))
        if side is None or not e.get('in'):
            continue
        for field, key in (('on', 'in'), ('off', 'out')):
            player = find_player(side['lineup'], _person(e.get(key), side['lineup'], names))
            if player:
                player[field].append(minute(e))
    for club, side in detail.items():
        if not any(e.get('club') == club and e.get('in') for e in timeline['subs']):
            for number, player in side['lineup'].items():
                if int(number) > 15:    # no replacements recorded: who came on isn't known
                    player['on_unknown'] = True
    return detail


class Source:
    name = 'lnr'

    def __init__(self, season: str, json_dir: Path):
        self.season = season
        self.names = NameBook(json_dir, 'pro-d2')

    def events(self) -> List[dict]:
        url = f'{BASE}/calendrier-et-resultats/{self.season}'
        first = get_page(f'{url}/j1')
        slugs = round_slugs(first or '', self.season)
        if not slugs:
            raise RuntimeError(f'could not read the round list from {url}/j1')
        today = datetime.now(PARIS).strftime('%Y-%m-%d')
        events = []
        for i, slug in enumerate(slugs):
            page = first if slug == 'j1' else get_page(f'{url}/{slug}')
            if page is None:
                raise RuntimeError(f'could not fetch {url}/{slug}')
            number = re.fullmatch(r'j(\d+)', slug)
            rnd = ({'round': int(number.group(1)), 'round_type': 'league'} if number
                   else {'round': max(i + 1, REGULAR_ROUNDS + 1), 'round_type': 'knockout'})
            events += parse_calendar(page, self.season, rnd, today)
        return events

    def detail(self, event: dict, match: dict) -> Optional[Dict[str, dict]]:
        page = get_page(event['url'])
        if page is None:
            return None
        if str(match.get('date', '')).endswith('T00:00:00.000Z'):   # a match we are adding
            when = re.search(r'(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)\+0[12]:00', page)
            if when and when.group(1)[:10] == event['date']:
                match['date'] = _iso(datetime.fromisoformat(when.group(1)))
        compositions = get_page(event['url'] + '/compositions')
        lineups = parse_lineups(compositions, self.names) if compositions else {}
        return build_detail(parse_timeline(page), lineups, self.names)
