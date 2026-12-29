"""Name each try (and kick) scorer so that it matches exactly one player in the line-up.

Three problems stop a scorer from being credited:

* a penalty try written as a try by a player called "Penalty" (:func:`fix_penalty_try`);
* a scorer spelt differently from the line-up (:func:`lineup_name`);
* a surname two players share, which only another source can settle (:func:`settle_shared`).

Nothing here guesses from position or scoring record.  What cannot be settled is left as it is.
"""
from __future__ import annotations

import collections
import re
import unicodedata

PENALTY_TRY_SEVEN_FROM = "2017-07-01"
_PENALTY_TRY_NAME = re.compile(r"(?i)\s*penalty([ -]try)?\.?\s*")


def plain(name: str) -> str:
    """Letters and digits only: no accents, capitals, apostrophes, hyphens, stops or spaces."""
    text = unicodedata.normalize("NFKD", name)
    return "".join(c for c in text.casefold() if c.isalnum() and c != "\u02bb" and not unicodedata.combining(c))


def _words(name: str) -> list[str]:
    return [w for w in (plain(p) for p in re.split(r"[ .\-]+", name)) if w]


def _one_edit(a: str, b: str) -> bool:
    """One letter inserted, dropped or changed, or two neighbours swapped."""
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    i = next((k for k, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    if len(a) == len(b):
        return a[i + 1:] == b[i + 1:] or (a[i:i + 2] == b[i:i + 2][::-1] and a[i + 2:] == b[i + 2:])
    short, long = sorted((a, b), key=len)
    return short[i:] == long[i + 1:]


def _endings(name: str) -> set[str]:
    """Every trailing run of a name's words, run together: the forms its surname may take."""
    words = _words(name)
    return {"".join(words[k:]) for k in range(len(words))}


def lineup_name(lineup: list[str], scorer: str) -> str | None:
    """The one line-up name that ``scorer`` is a different way of writing, or None.

    Tried in order, each needing exactly one player:

    1. the same name or surname once punctuation and accents are ignored ("Kerr Barlow", "Faiʻilagi");
    2. the same surname, and a first name that starts the same way ("Dan"/"Daniel", "Sc. Williams");
    3. a surname one letter out ("Wootton"/"Wooton"), for surnames of five letters or more.
    """
    who = plain(scorer)
    words = _words(scorer)
    if not who:
        return None
    found = [n for n in lineup if who in _endings(n)]
    if not found and len(words) > 1:
        for name in lineup:
            theirs = _words(name)
            for k in range(1, len(theirs)):
                surname = "".join(theirs[k:])
                given = next(("".join(words[:j]) for j in range(1, len(words)) if "".join(words[j:]) == surname), None)
                first = theirs[0]
                if given and (first.startswith(given) or given.startswith(first)
                              or (len(given) >= 3 and first.startswith(given[:3]))):
                    found.append(name)
                    break
    if not found and len(words) == 1 and len(who) >= 5:
        found = [n for n in lineup if any(len(e) >= 5 and _one_edit(who, e) for e in _endings(n))]
    return found[0] if len(found) == 1 else None


def fix_penalty_try(side: dict, event: dict, date: str) -> bool:
    """Turn a try by "Penalty" into a "Penalty Try" with no player.

    Worth 7 from July 2017 and 5 plus a conversion before; where the side's events add up to the final score with
    one of the two, that value is used whatever the date says.
    """
    if str(event.get("type", "")).lower() != "try" or not _PENALTY_TRY_NAME.fullmatch(str(event.get("player") or "")):
        return False
    scores = side.get("scores") or []
    converted = any(str(e.get("type", "")).lower() == "conversion"
                    and (e.get("minute") or 0) - (event.get("minute") or 0) in (0, 1) for e in scores)
    value = 5 if converted or date < PENALTY_TRY_SEVEN_FROM else 7
    if side.get("score") is not None:
        short = side["score"] - sum(e.get("value") or 0 for e in scores)
        if short == 0:
            value = event.get("value") or value
        elif short == 2:
            value = 7
    event.update(type="Penalty Try", player=None, value=value)
    return True


def settle_shared(candidates: list[str], events: list[dict], theirs: list[dict]) -> dict[int, str]:
    """Which of the players sharing a surname scored each try, according to another source.

    ``events`` are our tries written with that surname; ``theirs`` are the other source's tries for the same side,
    each ``{"player": full name, "minute": m}``.  Returns ``{index in events: line-up name}``.  A try is named when
    the other source gives all the surname's tries to one player (and at least as many as we have), or when exactly
    one of its tries by these players falls within two minutes of ours.
    """
    named = []
    for t in theirs:
        who = _words(str(t.get("player") or ""))
        hits = [c for c in candidates if _words(c) == who]
        if not hits and len(who) > 1:
            hits = [c for c in candidates
                    if _words(c)[0][0] == who[0][0] and _words(c)[1:] == who[1:]]
        if len(hits) == 1:
            named.append((hits[0], t.get("minute")))
    if not named:
        return {}
    if len({n for n, _ in named}) == 1 and len(named) >= len(events):
        return dict.fromkeys(range(len(events)), named[0][0])
    out, used = {}, collections.Counter()
    for i, event in enumerate(events):
        if event.get("minute") is None:
            continue
        near = [k for k, (_, m) in enumerate(named) if m is not None and abs(m - event["minute"]) <= 2]
        if len(near) == 1:
            out[i] = named[near[0]][0]
            used[near[0]] += 1
    return {i: n for i, n in out.items() if all(v == 1 for v in used.values())}
