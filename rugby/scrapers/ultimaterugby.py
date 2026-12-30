"""RFU Championship ("Champ Rugby") from ultimaterugby.com.

The season's fixture and result lists give teams, kick-off and score; a
match's ``commentary`` page its scoring (missed kicks included), cards and,
for some matches, replacements; its ``lineup`` page the 23s. Replacements'
shirt numbers aren't given, so they are numbered from 16 in the order listed.
Rounds aren't given either and are counted from each club's matches.
"""

import collections
import html
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional
from zoneinfo import ZoneInfo

from .common import NameBook, find_player, get_page, new_player, penalty_try, scoring, unique_lineup

BASE = 'https://www.ultimaterugby.com'
UK = ZoneInfo('Europe/London')
TEAMS = {
    'Ampthill Rugby': 'Ampthill', 'Blackheath Rugby': 'Blackheath', 'Caldy RFC': 'Caldy',
    'Chinnor RFC': 'Chinnor RFC Thame', 'Chinnor': 'Chinnor RFC Thame', 'Coventry Rugby': 'Coventry',
    'Hartpury University RFC': 'Hartpury', 'Nottingham Rugby': 'Nottingham', 'Richmond FC': 'Richmond',
    'London Scottish FC': 'London Scottish', 'Cambridge Rugby': 'Cambridge',
}
SCORES = {
    'try': ('Try', 5), 'conversion': ('Conversion', 2), 'penalty': ('Penalty', 3),
    'kick at goal': ('Penalty', 3),    # how the site labels a penalty that went over
    'penalty goal': ('Penalty', 3), 'drop goal': ('Drop goal', 3),
    'missed conversion': ('Missed conversion', 0), 'missed penalty': ('Missed penalty', 0),
    'missed drop goal': ('Missed drop goal', 0),
}
MAX_PAGES = 15
MATCH_LENGTH = timedelta(hours=3)


def _text(fragment: str) -> str:
    return ' '.join(html.unescape(re.sub(r'<[^>]+>', ' ', fragment)).split())


def parse_list(page: str, now: datetime) -> List[dict]:
    """The matches on one page of the fixtures or results list."""
    events = []
    for item in page.split('class="match-item"')[1:]:
        meta = dict(re.findall(r'itemprop="(name|url|startDate|eventStatus)" content="([^"]*)"', item)[::-1])
        title = re.match(r'(.+?) v (.+?) - ', html.unescape(meta.get('name', '')))
        number = re.search(r'/(\d+)$', meta.get('url', ''))
        if not (title and number and meta.get('startDate')) or 'To Be Confirmed' in title.groups():
            continue
        start = datetime.fromisoformat(meta['startDate']).astimezone(timezone.utc)
        # the site's times are an hour early while the UK is on summer time
        start += start.astimezone(UK).dst()
        scores = re.findall(r'class="score[^"]*">\s*(\d+)\s*</span>', item)
        completed = len(scores) == 2 and now - start >= MATCH_LENGTH
        if not completed and (start <= now - MATCH_LENGTH or meta.get('eventStatus') != 'Confirmed'):
            continue       # postponed or cancelled
        venue = re.search(r'itemprop="location".*?itemprop="name" content="([^"]*)"', item, re.S)
        home, away = (TEAMS.get(t, t) for t in title.groups())
        events.append({
            'id': number.group(1), 'url': meta['url'],
            'date': start.strftime('%Y-%m-%d'), 'kickoff': start.strftime('%Y-%m-%dT%H:%M:%S.000Z'),
            'home': home, 'away': away,
            'home_score': int(scores[0]) if completed else None,
            'away_score': int(scores[1]) if completed else None,
            'completed': completed,
            'venue': html.unescape(venue.group(1)) if venue else None, 'attendance': None,
        })
    return events


def number_rounds(events: List[dict]) -> None:
    """A match's round is how many league matches the busier of its clubs has
    then played; past a double round robin it is a play-off."""
    clubs = {e[side] for e in events for side in ('home', 'away')}
    regular = 2 * (len(clubs) - 1)
    played: collections.Counter = collections.Counter()
    for e in sorted(events, key=lambda e: e['kickoff']):
        played.update((e['home'], e['away']))
        rnd = max(played[e['home']], played[e['away']])
        e.update(round=rnd, round_type='league' if rnd <= regular else 'knockout')


def parse_lineups(page: str, names: NameBook) -> Dict[str, dict]:
    sides: Dict[str, Dict[str, dict]] = {'home': {}, 'away': {}}
    for side, lineup in sides.items():
        block = re.search(rf'<ul class="team-{side}">(.*?)</ul>', page, re.S)
        for number, name in re.findall(r'<li class="pos-(\d+)">.*?<span>(.*?)</span>',
                                       block.group(1) if block else '', re.S):
            lineup[str(int(number))] = new_player(names(_text(name)), int(number))
    if any(len(l) < 15 for l in sides.values()):
        return {}
    bench = page[page.find('>Substitutes<'):] if '>Substitutes<' in page else ''
    for side, lineup in sides.items():
        number = 16
        for cell in re.findall(rf'<td class="team-{side}">(.*?)</td>', bench, re.S):
            name = re.search(r'<span class="name">(.*?)</span>', cell, re.S)
            if name and _text(name.group(1)):
                lineup[str(number)] = new_player(names(_text(name.group(1))), number)
                number += 1
    return {side: unique_lineup(lineup) for side, lineup in sides.items()}


def parse_commentary(page: str) -> List[dict]:
    """Timeline entries in match order: side, minute, kind and the names shown."""
    entries = []
    for part in page.split('<div class="event event-')[1:]:
        side = re.match(r'(home|away)"', part)
        minute = re.search(r'class="time">\s*(\d+)(?:\s*\+\s*(\d+))?', part)
        who = re.search(r'<b>(.*?)</b>', part, re.S)
        kind = re.search(r'class="text-muted">(.*?)</div>', part, re.S)
        if side and minute and kind:
            names = [_text(n) for n in re.split(r'<br\s*/?>', who.group(1))] if who else []
            entries.append({'side': side.group(1), # older matches number the kinds ("Try 1")
                            'kind': re.sub(r'\s+\d+$', '', _text(kind.group(1)).lower()),
                            'minute': int(minute.group(1)) + int(minute.group(2) or 0),
                            'names': [n for n in names if n]})
    return entries[::-1]      # the page lists the latest first


def build_detail(entries: List[dict], lineups: Dict[str, dict], names: NameBook) -> Dict[str, dict]:
    detail = {side: {'lineup': lineups.get(side) or {}, 'scores': []} for side in ('home', 'away')}
    for e in sorted(entries, key=lambda e: e['minute']):
        side, at = detail[e['side']], e['minute']
        players = [find_player(side['lineup'], names(n)) for n in e['names']]
        first = players[0] if players else None
        who = first['name'] if first else (names(e['names'][0]) if e['names'] else None) or None
        if e['kind'] == 'penalty try':
            side['scores'] += penalty_try(at)
        elif e['kind'] in SCORES:
            kind, value = SCORES[e['kind']]
            side['scores'].append(scoring(at, kind, who, value))
        elif e['kind'] in ('yellow card', 'red card') and first:
            first['yellows' if e['kind'] == 'yellow card' else 'reds'].append(at)
        elif e['kind'] == 'substitution':      # first name comes on, second goes off
            for field, player in zip(('on', 'off'), players):
                if player:
                    player[field].append(at)
    for key, side in detail.items():
        if not any(e['kind'] == 'substitution' and e['side'] == key for e in entries):
            for number, player in side['lineup'].items():
                if int(number) > 15:    # no replacements recorded: who came on isn't known
                    player['on_unknown'] = True
    return detail


class Source:
    name = 'ultimaterugby'

    def __init__(self, season: str, json_dir: Path):
        start = int(season.split('-')[0])
        self.url = f'{BASE}/champ-rugby-{start}-{(start + 1) % 100:02d}'
        self.names = NameBook(json_dir, 'championship')

    def events(self) -> List[dict]:
        now = datetime.now(timezone.utc)
        found: Dict[str, dict] = {}
        for listing in ('results', 'matches'):
            for number in range(1, MAX_PAGES + 1):
                page = get_page(f'{self.url}/{listing}?page={number}')
                if page is None:
                    raise RuntimeError(f'could not fetch {self.url}/{listing}?page={number}')
                new = {e['id']: e for e in parse_list(page, now) if e['id'] not in found}
                found.update(new)
                if f'{listing}?page={number + 1}"' not in page:
                    break
        events = sorted(found.values(), key=lambda e: e['kickoff'])
        number_rounds(events)
        return events

    def detail(self, event: dict, match: dict) -> Optional[Dict[str, dict]]:
        commentary = get_page(event['url'] + '/commentary')
        if commentary is None:
            return None
        page = get_page(event['url'] + '/lineup')
        lineups = parse_lineups(page, self.names) if page else {}
        return build_detail(parse_commentary(commentary), lineups, self.names)


class UnlockedSource(Source):
    """Super Rugby Unlocked, South Africa's replacement domestic season of
    2020. Same pages as the Championship, under another slug."""

    def __init__(self, season: str, json_dir: Path):
        self.url = f'{BASE}/super-rugby-unlocked'     # only ever played once
        self.names = NameBook(json_dir, 'super-rugby')
