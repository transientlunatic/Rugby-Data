"""Find played matches whose scoring events are missing or don't add up to the score.

Offline: reads the season files only. A match is *complete* if each side's
events sum to its final score. It has a *gap* if a side has no events at all
(``none``), the events sum to a different total (``partial``), or the only shortfall is the
automatic conversion after a penalty try (``penalty_try``). Anything that
needs try counts (bonus points, top try scorers) can only trust complete matches.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, Iterator, List

from .espn_sync import load_matches

_FILE = re.compile(r'^(?P<prefix>.+)-(?P<season>\d{4}-\d{4})\.json$')


def _events_total(side: dict) -> int:
    return sum(int(e.get('value') or 0) for e in side.get('scores') or [])


def missing_penalty_try_conversions(side: dict) -> int:
    """Penalty tries (5 points in the events) with no conversion event at the same or next minute.

    A penalty try has been worth 7 since 2017: 5 plus an automatic conversion, which some
    sources leave out of the play-by-play."""
    ev = side.get('scores') or []
    n = 0
    for e in ev:
        if e.get('type') == 'Penalty Try' and not any(
                x.get('type') == 'Conversion' and x.get('minute') in (e.get('minute'), (e.get('minute') or 0) + 1)
                for x in ev):
            n += 1
    return n


def match_gap(m: dict) -> dict | None:
    """``None`` if the match is unplayed or complete; otherwise how it falls short."""
    home, away = m.get('home'), m.get('away')
    if not isinstance(home, dict) or not isinstance(away, dict):
        return None
    hs, as_ = home.get('score'), away.get('score')
    if not isinstance(hs, int) or not isinstance(as_, int) or m.get('status') in ('void', 'awarded'):
        return None
    if (hs, as_) == (0, 0):
        return None
    have = {s: bool(side.get('scores')) for s, side in (('home', home), ('away', away))}
    totals = (_events_total(home), _events_total(away))
    if totals == (hs, as_):
        return None
    kind = 'none' if not any(have.values()) else 'partial'
    if kind == 'partial' and all(short == 2 * missing_penalty_try_conversions(side)
                                 for short, side in ((hs - totals[0], home), (as_ - totals[1], away))):
        kind = 'penalty_try'   # only the automatic conversion after a penalty try is missing
    return dict(kind=kind, date=str(m.get('date'))[:10], home=home.get('team'), away=away.get('team'),
                score=(hs, as_), events=totals, round=m.get('round'))


def directory_gaps(json_dir: Path, prefixes: List[str] | None = None, season: str | None = None) -> Iterator[Dict]:
    """Yield one record per gap, plus a ``summary`` per season file."""
    for path in sorted(Path(json_dir).glob('*.json')):
        mt = _FILE.match(path.name)
        if not mt or (prefixes and mt['prefix'] not in prefixes) or (season and mt['season'] != season):
            continue
        matches = load_matches(path)
        if matches is None:
            continue
        played = gaps = 0
        for m in matches:
            if not isinstance(m.get('home'), dict) or not isinstance(m['home'].get('score'), int):
                continue
            played += 1
            g = match_gap(m)
            if g:
                gaps += 1
                yield dict(record='gap', league=mt['prefix'], season=mt['season'], **g)
        yield dict(record='summary', league=mt['prefix'], season=mt['season'], played=played, gaps=gaps)


def fix_penalty_try_conversions(matches: List[dict]) -> int:
    """Add the automatic conversion after a penalty try where that is exactly what is missing.

    Only touches a match whose every shortfall is accounted for by it (kind ``penalty_try``).
    The added event is a ``Conversion`` worth 2 with no player, one minute after the penalty
    try, and the match is tagged ``"events_fix": "penalty_try_conversion"``. Returns the
    number of matches changed."""
    changed = 0
    for m in matches:
        g = match_gap(m)
        if not g or g['kind'] != 'penalty_try':
            continue
        for s in ('home', 'away'):
            ev = m[s].get('scores') or []
            for e in list(ev):
                if e.get('type') == 'Penalty Try' and not any(
                        x.get('type') == 'Conversion' and x.get('minute') in (e.get('minute'), (e.get('minute') or 0) + 1)
                        for x in ev):
                    ev.append({'minute': e.get('minute'), 'type': 'Conversion', 'player': None, 'value': 2})
            ev.sort(key=lambda x: (x.get('minute') or 0, x.get('type') != 'Penalty Try'))
            m[s]['scores'] = ev
        m['events_fix'] = 'penalty_try_conversion'
        changed += 1
    return changed
