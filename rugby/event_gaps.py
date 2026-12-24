"""Find played matches whose scoring events are missing or don't add up to the score.

Offline: reads the season files only. A match is *complete* if each side's
events sum to its final score. It has a *gap* if a side has no events at all
(``none``) or the events sum to a different total (``partial``). Anything that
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
