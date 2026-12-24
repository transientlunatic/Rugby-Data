"""Matches, lineups and scorers from a Wikipedia page of international fixtures.

Used for pages the standard ``extract_rugbybox_templates`` only partly reads
(the Nations Championship, tour pages): every ``{{rugbybox}}`` is found by
matching braces and the lineup tables that follow it are read as well.
"""

import re
from typing import Dict, Iterator, List, Optional, Tuple

from rugby.scrapers.six_nations import (extract_lineups_from_match_section, get_championship_page_wikitext,
                                        parse_rugbybox, transform_to_standard_format)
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
