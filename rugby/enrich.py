"""Add or improve lineups from ESPN (see ``scrapers/espn.py`` for coverage and limits)."""

import collections
import json
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional

from .scrapers.espn import (ESPN_LEAGUES, REQUEST_PAUSE, fetch_events, fetch_lineups,
                            find_event, is_better)


def season_years(season: str, calendar_year: bool) -> List[int]:
    start, end = (int(x) for x in season.split('-'))
    return [start] if calendar_year else [start, end]


def seasons_on_disk(json_dir: Path, prefix: str) -> List[str]:
    out = []
    for p in sorted(Path(json_dir).glob(f'{prefix}-*.json')):
        tail = p.stem[len(prefix) + 1:]
        if (len(tail) == 9 and tail[4] == '-' or len(tail) == 4) and tail.replace('-', '').isdigit():
            out.append(tail)
    return out


def enrich_season(league: str, season: str, json_dir: Path, dry_run: bool = False,
                  events_cache: Optional[Dict] = None) -> Dict:
    """Fill or improve lineups for one file. Returns counts, including why
    matches were skipped."""
    cfg = ESPN_LEAGUES[league]
    path = Path(json_dir) / f'{league}-{season}.json'
    stats = collections.Counter()
    try:
        matches = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        stats['no_file'] = 1
        return dict(stats)
    if not isinstance(matches, list):
        stats['legacy_format'] = 1
        return dict(stats)

    events: List[dict] = []
    for y in season_years(season, cfg['calendar_year']):
        key = (cfg['slug'], y)
        if events_cache is not None and key in events_cache:
            events += events_cache[key]
            continue
        got = fetch_events(cfg['slug'], y)
        time.sleep(REQUEST_PAUSE)
        if events_cache is not None:
            events_cache[key] = got
        events += got

    changed = False
    for m in matches:
        if (m.get('home') or {}).get('score') is None or m.get('status') == 'void':
            continue
        stats['matches'] += 1
        existing = (m['home'].get('lineup'), m['away'].get('lineup'))
        event, why = find_event(m, events)
        if event is None:
            stats['skip_' + why] += 1
            continue
        # Only fetch the roster if it could matter: we have no complete lineup,
        # or ours has no minutes and might be shorter.
        if existing[0] and existing[1] and any(
                p.get('off') or p.get('reds') or p.get('yellows') for lu in existing for p in lu.values()):
            stats['kept_has_minutes'] += 1
            continue
        new = fetch_lineups(cfg['slug'], event['id'])
        time.sleep(REQUEST_PAUSE)
        if new is None:
            stats['skip_no_roster'] += 1
            continue
        if not (is_better(existing[0], new['home']) or is_better(existing[1], new['away'])):
            stats['kept_existing'] += 1
            continue
        stats['improved' if (existing[0] or existing[1]) else 'added'] += 1
        for side in ('home', 'away'):
            if is_better(m[side].get('lineup'), new[side]):
                m[side]['lineup'] = new[side]
        m['lineup_source'] = 'espn'
        changed = True

    if changed and not dry_run:
        path.write_text(json.dumps(matches, indent=2))
    return dict(stats)


def _events_total(side: dict) -> Optional[int]:
    """Points our own scoring events add up to, or None if the match has none."""
    scores = side.get('scores') or []
    return sum(s.get('value') or 0 for s in scores) if scores else None


def _day(value) -> Optional[datetime]:
    try:
        return datetime.strptime(str(value)[:10], '%Y-%m-%d')
    except ValueError:
        return None


def season_mismatches(league: str, season: str, json_dir: Path,
                      events_cache: Optional[Dict] = None) -> List[Dict]:
    """Matches where our file and ESPN agree on the teams but not the result.

    Two kinds: ``score`` (same teams, date within a day, different score) and
    ``date`` (same teams and score, but more than a day apart, and neither side
    paired with anything else). Each record carries our scoring-event totals
    (None when the match has no events), which show which score our own data
    supports. Nothing is written.
    """
    from .scrapers.espn import same_team

    cfg = ESPN_LEAGUES[league]
    path = Path(json_dir) / f'{league}-{season}.json'
    try:
        matches = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return []
    if not isinstance(matches, list):
        return []
    events: List[dict] = []
    for y in season_years(season, cfg['calendar_year']):
        key = (cfg['slug'], y)
        if events_cache is not None and key in events_cache:
            events += events_cache[key]
            continue
        got = fetch_events(cfg['slug'], y)
        time.sleep(REQUEST_PAUSE)
        if events_cache is not None:
            events_cache[key] = got
        events += got

    out: List[Dict] = []
    unpaired = []                       # our matches with no ESPN event at all
    paired_ids = set()
    for m in matches:
        h, a = m.get('home') or {}, m.get('away') or {}
        if h.get('score') is None or a.get('score') is None or m.get('status') == 'void':
            continue
        event, why = find_event(m, events)
        if event is not None:
            paired_ids.add(event['id'])
            continue
        day = _day(m.get('date'))
        if why == 'score_mismatch' and day:
            window = {(day + timedelta(days=d)).strftime('%Y-%m-%d') for d in (-1, 0, 1)}
            for e in events:
                if e['date'] in window and same_team(h.get('team', ''), e['home']) \
                        and same_team(a.get('team', ''), e['away']):
                    out.append({'kind': 'score', 'league': league, 'season': season,
                                'date': str(m['date'])[:10], 'espn_date': e['date'],
                                'home': h['team'], 'away': a['team'],
                                'ours': (h['score'], a['score']), 'espn': (e['home_score'], e['away_score']),
                                'our_events': (_events_total(h), _events_total(a)),
                                'espn_id': e['id']})
                    paired_ids.add(e['id'])
        elif why == 'no_event':
            unpaired.append(m)
    for m in unpaired:
        h, a = m['home'], m['away']
        day = _day(m.get('date'))
        if not day:
            continue
        same = [e for e in events if e['id'] not in paired_ids
                and same_team(h.get('team', ''), e['home']) and same_team(a.get('team', ''), e['away'])
                and (e['home_score'], e['away_score']) == (h['score'], a['score'])]
        if len(same) == 1:
            e = same[0]
            out.append({'kind': 'date', 'league': league, 'season': season,
                        'date': str(m['date'])[:10], 'espn_date': e['date'],
                        'home': h['team'], 'away': a['team'],
                        'ours': (h['score'], a['score']), 'espn': (e['home_score'], e['away_score']),
                        'our_events': (_events_total(h), _events_total(a)), 'espn_id': e['id']})
            paired_ids.add(e['id'])
    return out
