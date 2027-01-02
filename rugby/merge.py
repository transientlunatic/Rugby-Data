"""Merge freshly fetched matches into a season file without losing anything.

A source that is scraped again often returns less than we hold: fewer matches
(a page that has been split or trimmed), no line-ups, or names and events that
we have since corrected by hand.  :func:`merge_matches` therefore only ever
adds to or completes what is there:

* a match we hold is never dropped, except a TBC knockout slot that has now
  been filled;
* a score is never replaced by nothing;
* a line-up is kept once the match has been played, unless the new one records
  substitution minutes and ours doesn't;
* scoring events are only replaced if ours don't add up to the score and the
  new ones do (or neither does and the new list is longer).
"""

import copy
from datetime import datetime
from typing import Dict, List, Optional

from .scorers import fix_penalty_try, lineup_name
from .team_names import canonical_team_name

SIDES = ("home", "away")
PLACEHOLDERS = {"TBC", "TBD", "", None}
# An unplayed fixture this far from ours, with the same teams, has been moved.
MOVED_DAYS = 60


def _empty(value) -> bool:
    return value is None or value == "" or value == [] or value == {}


def _side(m: dict, s: str) -> dict:
    return m.get(s) or {}


def _teams(m: dict) -> tuple:
    return tuple(canonical_team_name(_side(m, s).get("team")) or "" for s in SIDES)


def _day(m: dict) -> Optional[datetime]:
    try:
        return datetime.strptime(str(m.get("date", ""))[:10], "%Y-%m-%d")
    except ValueError:
        return None


def _apart(a: dict, b: dict) -> Optional[int]:
    x, y = _day(a), _day(b)
    return None if x is None or y is None else abs((x - y).days)


def _played(m: dict) -> bool:
    return all(_side(m, s).get("score") is not None for s in SIDES)


def _has_minutes(lineup: Optional[dict]) -> bool:
    """Whether any substitution is timed (a starter's ``on: [0]`` doesn't count)."""
    return any(p.get("off") or any(t for t in p.get("on") or []) for p in (lineup or {}).values())


def _adds_up(events: list, score) -> bool:
    return score is not None and sum(e.get("value") or 0 for e in events) == score


def _pair(existing: List[dict], fetched: List[dict]) -> Dict[int, tuple]:
    """``{fetched index: (existing index, swapped)}``, strictest matches first."""
    pairs: Dict[int, tuple] = {}
    used = set()

    def attempt(test):
        for i, new in enumerate(fetched):
            if i in pairs or set(_teams(new)) <= PLACEHOLDERS:
                continue
            hits = [(j, swapped) for j, old in enumerate(existing)
                    if j not in used and (swapped := test(old, new)) is not None]
            if len(hits) == 1:
                pairs[i] = hits[0]
                used.add(hits[0][0])

    def same_day(old, new):
        return False if _apart(old, new) == 0 and _teams(old) == _teams(new) else None

    def near(old, new):
        days = _apart(old, new)
        if days is None or days > 1:
            return None
        if _teams(old) == _teams(new):
            return False
        return True if _teams(old) == _teams(new)[::-1] else None

    def moved(old, new):
        days = _apart(old, new)
        if _played(old) or old.get("status") == "void" or days is None or days > MOVED_DAYS:
            return None
        return False if _teams(old) == _teams(new) else None

    for test in (same_day, near, moved):
        attempt(test)
    return pairs


def _merge_events(old: list, new: list, score, side: dict, date: str) -> list:
    if not new:
        return old
    if old:
        if _adds_up(old, score):
            return old
        if not _adds_up(new, score) and len(new) <= len(old):
            return old
    names = [p.get("name") for p in (side.get("lineup") or {}).values() if p.get("name")]
    held = {(e.get("minute"), e.get("type")): e.get("player") for e in old}
    out = copy.deepcopy(new)
    for event in out:
        if fix_penalty_try(side, event, date):
            continue
        player = held.get((event.get("minute"), event.get("type"))) or event.get("player")
        if player and player not in names:
            player = lineup_name(names, player) or player
        event["player"] = player
    return out


def merge_match(old: dict, new: dict) -> dict:
    """``old`` completed with whatever ``new`` adds.  Sides must be the same way round."""
    merged = copy.deepcopy(old)
    played_before = _played(old)
    for key, value in new.items():
        if key in SIDES or _empty(value):
            continue
        if key == "round" and value == 0 and merged.get(key):
            continue
        if key == "date" and str(merged.get(key, ""))[:10] == str(value)[:10]:
            if str(value)[11:16] in ("", "00:00"):
                continue
        merged[key] = value

    void = old.get("status") == "void" and not any(_side(new, s).get("score") for s in SIDES)
    for s in SIDES:
        ours, theirs = merged.setdefault(s, {}), _side(new, s)
        before = _side(old, s)
        for key, value in theirs.items():
            if key in ("lineup", "scores") or _empty(value) or (key == "score" and void):
                continue
            ours[key] = value

        held, got = before.get("lineup"), theirs.get("lineup")
        if got and (not held or not played_before
                    or (not _has_minutes(held) and _has_minutes(got) and len(got) >= len(held))):
            ours["lineup"] = got
        if not void:
            events = _merge_events(before.get("scores") or [], theirs.get("scores") or [],
                                   ours.get("score"), ours, str(merged.get("date", ""))[:10])
            if events or "scores" in ours:
                ours["scores"] = events
    if merged.get("status") == "void" and any(_side(merged, s).get("score") for s in SIDES):
        del merged["status"]
    return merged


def merge_matches(existing: List[dict], fetched: List[dict]) -> List[dict]:
    """The season file's matches with ``fetched`` merged in, in date order."""
    pairs = _pair(existing, fetched)
    updates = {}
    for i, (j, swapped) in pairs.items():
        new = fetched[i]
        if swapped:
            new = {**new, "home": _side(new, "away"), "away": _side(new, "home")}
        updates[j] = merge_match(existing[j], new)

    added = [new for i, new in enumerate(fetched) if i not in pairs]
    out = []
    for j, old in enumerate(existing):
        if j in updates:
            out.append(updates[j])
        elif (set(_teams(old)) <= PLACEHOLDERS and not _played(old)
              and any(not set(_teams(new)) <= PLACEHOLDERS and (d := _apart(old, new)) is not None and d <= 1
                      for new in added)):
            continue    # the slot now has its teams
        else:
            out.append(old)
    # don't add a fetched match that only failed to pair because ours is duplicated
    for new in added:
        if not any(_teams(new) == _teams(old) and _apart(old, new) == 0
                   and not set(_teams(new)) <= PLACEHOLDERS for old in existing):
            if set(_teams(new)) <= PLACEHOLDERS and any(
                    set(_teams(old)) <= PLACEHOLDERS and old.get("date") == new.get("date") for old in existing):
                continue
            out.append(new)
    out.sort(key=lambda m: str(m.get("date") or ""))
    return out
