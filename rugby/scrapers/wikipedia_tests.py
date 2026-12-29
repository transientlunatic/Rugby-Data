"""Matches, lineups and scorers from a Wikipedia page of international fixtures.

Used for pages the standard ``extract_rugbybox_templates`` only partly reads
(the Nations Championship, tour pages): every ``{{rugbybox}}`` is found by
matching braces and the lineup tables that follow it are read as well.
"""

import calendar
import re
from typing import Dict, Iterator, List, Optional, Tuple

from rugby.scrapers.six_nations import (cell_events, clean_team_name, extract_lineups_from_match_section, get_championship_page_wikitext,
                                        lineup_player_name,
                                        parse_rugbybox, transform_to_standard_format)
from rugby.scrapers.espn import same_team
from rugby.team_names import normalise_match_teams

#: Wikipedia pages that hold a year's fixtures when there is no "mid-year/end-of-year" page.
#: ``(page title, first date, last date)`` per calendar year and window.
NATIONS_CHAMPIONSHIP_2026 = {
    'mid-year': [('2026 Nations Championship Southern Hemisphere Series', '2026-06-01', '2026-09-30')],
    'end-of-year': [('2026 Nations Championship Northern Hemisphere Series', '2026-10-01', None),
                    ('2026 Nations Championship Finals', '2026-10-01', None),
                    ('2026 Nations Championship', '2026-10-01', None)],
}


def rugbyboxes(wikitext: str) -> Iterator[str]:
    """Every {{rugbybox ...}} template, nested templates included."""
    for m in re.finditer(r'\{\{\s*rugbybox\b', wikitext, re.I):
        depth, j = 0, m.start()
        while j < len(wikitext):
            if wikitext.startswith('{{', j):
                depth, j = depth + 1, j + 2
            elif wikitext.startswith('}}', j):
                depth, j = depth - 1, j + 2
                if depth == 0:
                    break
            else:
                j += 1
        yield wikitext[m.start():j]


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


# Tour pages give each side's team as one line of prose:
# <small>'\''New Zealand:'\'' 15. [[A]], 14. [[B]], ... 1. [[C]], – ''replacements:'' 16. [[D]]</small>
INLINE_LINEUP = re.compile(r"'''(?P<team>[^\n]+?)'''\s*:?\s*(?P<players>15\s*[.\-–]?\s*\[\[[^\n]*)")
INLINE_PLAYER = re.compile(r"(?<![\w|])(?P<number>\d{1,2})\s*[.\-–]?\s*(?P<name>\[\[[^\]]+\]\]|[A-Z][^,\[\]{}<(–\d]+)")
POSITIONS = ['LP', 'HK', 'TP', 'LK', 'LK', 'BF', 'OF', 'N8', 'SH', 'FH', 'LW', 'IC', 'OC', 'RW', 'FB']


def _plain(text: str) -> str:
    """Wiki markup to the words it shows: links keep their label, flags and templates go."""
    text = re.sub(r'\{\{[^{}]*\}\}', '', text)
    text = re.sub(r'\[\[(?:[^\]|]*\|)?([^\]|]*)\]\]', r'\1', text)
    return text.replace("''", '').strip(' :')


def inline_lineups(text: str) -> List[Tuple[str, Dict]]:
    """``(team label, lineup)`` for each prose lineup line with a full starting fifteen."""
    out = []
    for line in INLINE_LINEUP.finditer(text):
        lineup = {}
        for player in INLINE_PLAYER.finditer(line['players']):
            number, name = int(player['number']), _plain(player['name']).strip(' .')
            if not name or not 1 <= number <= 23 or str(number) in lineup:
                continue
            starter = number <= 15
            lineup[str(number)] = {'name': name, 'on': [0] if starter else [], 'off': [], 'reds': [], 'yellows': []}
            if starter:
                lineup[str(number)]['position'] = POSITIONS[number - 1]
        if all(str(n) in lineup for n in range(1, 16)):
            out.append((_plain(line['team']), lineup))
    return out


# Some tour pages give both sides in one table:
# |home name||POS||number||POS||away name, with {{suboff|74}} and the like by the name.
SIDE_BY_SIDE_ROW = re.compile(r'^\|(?P<home>[^\n]*?)\|\|[^\n|]*\|?\s*[A-Z0-9]{1,3}\s*\|\|[^\n|]*\|?\s*(?P<number>\d{1,2})\s*\|\|[^\n|]*?\|\|(?P<away>[^\n]*)$', re.M)
MARKS = {'substitution_off': 'off', 'substitution_on': 'on', 'yellow_card': 'yellows', 'red_card': 'reds'}


def _table_player(cell: str, number: int) -> Optional[Dict]:
    name = lineup_player_name(cell)
    if not name:
        return None
    player = {'name': name.strip(), 'on': [0] if number <= 15 else [], 'off': [], 'reds': [], 'yellows': []}
    for event in cell_events(cell):
        if event['minute'] is not None:
            player[MARKS[event['type']]].append(event['minute'])
        elif event['type'] == 'substitution_on':
            player['on_unknown'] = True
    if number <= 15:
        player['position'] = POSITIONS[number - 1]
    return player


def side_by_side_lineups(text: str) -> Tuple[Dict, Dict]:
    """(home, away) from a two-team table, or empty if it lacks a full fifteen each."""
    home, away = {}, {}
    for row in SIDE_BY_SIDE_ROW.finditer(text):
        number = int(row['number'])
        for lineup, cell in ((home, row['home']), (away, row['away'])):
            player = _table_player(cell, number) if 1 <= number <= 23 else None
            if player:
                lineup.setdefault(str(number), player)
    full = all(str(n) in side for side in (home, away) for n in range(1, 16))
    return (home, away) if full else ({}, {})


def _one_parameter_per_line(box: str) -> str:
    """Start a new line at each of the template's own "|", not those in links or templates."""
    out, depth, i = [], 0, 0
    while i < len(box):
        pair = box[i:i + 2]
        if pair in ('{{', '[[', '}}', ']]'):
            depth += 1 if pair in ('{{', '[[') else -1
            out.append(pair)
            i += 2
            continue
        out.append('\n|' if box[i] == '|' and depth == 1 else box[i])
        i += 1
    return ''.join(out)


def _a_side(template) -> str:
    """{{ruA|ARG}} is a second team: its ``name=`` if given, else "Argentina A"."""
    code, *rest = template[1].split('|')
    named = next((r.split('=', 1)[1].strip() for r in rest if r.strip().startswith('name=')), None)
    return named or f"{clean_team_name('{{ru|' + code.strip() + '}}')} A"


def tidy_box(box: str, year: int = None) -> str:
    """Make a rugbybox readable by the parser: one parameter per line, no
    "(1 BP)" bonus-point notes by the teams, and ``year`` on a date lacking one."""
    box = re.sub(r'\{\{\s*ruA(?:-rt)?\s*\|([^{}]*)\}\}', _a_side, box, flags=re.I)
    box = re.sub(r'\(\s*\d\s*(?:BP|TBP|LBP)\s*\)', '', _one_parameter_per_line(box))
    # Some pages end each line with "|" and name the parameter on the next one
    box = re.sub(r'\n\|\s+(?=\w+\s*=)', '\n|', box)
    # "New Zealand Māori|old" (an old-badge argument) and "August 23, 2025" dates
    box = re.sub(r'(\{\{\s*ru(?:-rt)?\s*\|[^|{}]+)\|old\}\}', r'\1}}', box, flags=re.I)
    box = re.sub(r'(\n\|\s*date\s*=[ \t]*)([A-Z][a-z]+) (\d{1,2}), (\d{4})', r'\1\3 \2 \4', box)
    # "19/07/2002", "18:00 2009-10-24", "31 Aug 2012" and bold club names
    box = re.sub(r'(\n\|\s*date\s*=[ \t]*)(?:\d{1,2}:\d{2}\s+)?(\d{4})-(\d\d)-(\d\d)',
                 lambda m: f'{m[1]}{int(m[4])} {calendar.month_name[int(m[3])]} {m[2]}', box)
    box = re.sub(r'(\n\|\s*date\s*=[ \t]*)(\d{1,2})/(\d{1,2})/(\d{4})',
                 lambda m: f'{m[1]}{int(m[2])} {calendar.month_name[int(m[3])]} {m[4]}', box)
    box = re.sub(r'(\n\|\s*date\s*=[ \t]*\d{1,2} )(Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\b\.?',
                 lambda m: m[1] + calendar.month_name[list(calendar.month_abbr).index(m[2][:3])], box)
    box = re.sub(r"(\n\|\s*(?:home|away)\s*=[^\n]*)", lambda m: m[1].replace("'''", ''), box)
    if year:
        box = re.sub(r'(\n\|\s*date\s*=[ \t]*)(\d{1,2}\s+[A-Z][a-z]+\b)(?![ \t]*\d{4})', rf'\1\2 {year}', box)
    return box


def wiki_matches(wikitext: str, since: str = None, until: str = None, year: int = None, clubs: bool = False):
    out = []
    for box, after in boxes_with_lineups(wikitext):
        parsed = parse_rugbybox(tidy_box(box, year))
        if not parsed:
            continue
        home = away = None
        if after.strip():
            home, away = extract_lineups_from_match_section(after)
        m = normalise_match_teams(transform_to_standard_format(parsed, home, away))
        for side in ('home', 'away'):
            if len(m[side].get('lineup') or {}) == 1:   # a stray row, not a team
                m[side]['lineup'] = {}
        if not m['home'].get('lineup') and not m['away'].get('lineup'):
            m['home']['lineup'], m['away']['lineup'] = side_by_side_lineups(after)
        for label, lineup in inline_lineups(after):
            for side in ('home', 'away'):
                if not m[side].get('lineup') and same_team(m[side]['team'], label):
                    m[side]['lineup'] = lineup
                    break
        date = str(m.get('date', ''))[:10]
        if m['home'].get('score') is None or not date[:4].isdigit():
            continue
        if not clubs and (NOT_A_TEST.search(m['home']['team']) or NOT_A_TEST.search(m['away']['team'])):
            continue
        if (since and date < since) or (until and date > until):
            continue
        for side in ('home', 'away'):
            for event in m[side].get('scores') or []:
                if event.get('type') == 'Try' and str(event.get('player', '')).lower() == 'penalty try':
                    event['type'] = 'Penalty Try'   # 5 here; fix-penalty-tries adds the conversion
            m[side].setdefault('scores', [])
            m[side].setdefault('lineup', {})
        out.append(m)
    return out



def scrape_nations_championship(year: int, window: str) -> List[Dict]:
    """Matches of the 2026 Nations Championship in the 'mid-year' (July) or 'end-of-year' (November) window."""
    pages = NATIONS_CHAMPIONSHIP_2026 if year == 2026 else {}
    out: List[Dict] = []
    for title, since, until in pages.get(window, []):
        text = get_championship_page_wikitext(year, 'Nations Championship', page_title=title)
        if not text:
            continue
        for m in wiki_matches(text, since, until):
            if not any(o['date'][:10] == m['date'][:10] and o['home']['team'] == m['home']['team'] for o in out):
                out.append(m)
    return out
