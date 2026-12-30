"""Join players recorded by an initial ("S Simmonds") or surname ("Whitten") to their full name.

Players are identified by name alone, so a short form used by one source splits a career in two.  :func:`propose`
finds the cases that can be settled from the match files and :func:`apply_table` rewrites them from the reviewed
table in ``player_names.json``, one row per (team, short name, span of seasons).

A short name is joined to a full name only when, at the same team:

* the surname matches (and the initial, where there is one), ignoring accents, case and punctuation;
* the full name appears in an overlapping or adjacent season;
* it is the only such full name;
* the two never appear in the same matchday squad; and
* they play in the same part of the team (front row, back five of the scrum, half-backs or outside backs).

Everything else is left alone and returned for a person to look at.

Full names that differ only in accents, capitals, punctuation or spacing ("Gael Fickou" and "Gaël Fickou",
"Alun Wyn Jones" and "Alun-Wyn Jones") are handled separately, by
:func:`propose_spellings` and ``player_spellings.json``.  Two such spellings are taken to be one player only when
they play in the same part of the team, either for the same team in overlapping or adjacent seasons or with careers
no more than two seasons apart, and never both in one match or for different teams on one day.  Spellings differing only in capitals need
just the last two conditions.  The rename applies only to the teams listed in the row.
"""
from __future__ import annotations

import collections
import json
import re
import unicodedata
from pathlib import Path
from typing import Iterator

TABLE = Path(__file__).with_name("player_names.json")
SPELLINGS = Path(__file__).with_name("player_spellings.json")
# Seasons allowed between two spellings' careers when they share no team.
MAX_SEASON_GAP = 2
# An accented spelling is preferred if it has at least this share of a player's appearances.
MIN_ACCENTED_SHARE = 0.2
SIDES = ("home", "away")
# Share of a short name's starts that must be in a unit where the full name has also started.
MIN_POSITION_MATCH = 0.5
_UNITS = {**dict.fromkeys(range(1, 4), "front row"), **dict.fromkeys(range(4, 9), "back five"),
          9: "half-back", 10: "half-back", **dict.fromkeys(range(11, 16), "back")}


def _fold(name: str) -> list[str]:
    """Name parts without accents, case or punctuation."""
    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return text.replace(".", " ").replace("'", "").split()


def _kind(name: str) -> str:
    """"initial", "surname" or "full".  Two-letter forenames ("TJ Perenara") count as full."""
    parts = name.replace(".", " ").split()
    if len(parts) == 1:
        return "surname" if len(parts[0]) > 1 else "full"
    return "initial" if parts and len(parts[0]) == 1 else "full"


def _season(date: str) -> int:
    return int(date[:4]) if int(date[5:7]) >= 7 else int(date[:4]) - 1


def _matches(data) -> list:
    return data.get("matches", []) if isinstance(data, dict) else data


def _sides(match: dict) -> Iterator[tuple[str, str, dict]]:
    """(team, side, side data) for each side with a usable team name."""
    for side in SIDES:
        block = match.get(side)
        if not isinstance(block, dict):
            continue
        team = block.get("team")
        team = team.get("name") if isinstance(team, dict) else team
        if team and not re.fullmatch(r"\d+px", str(team)):
            yield team, side, block


def propose(directory: Path) -> tuple[list[dict], list[dict]]:
    """Return ``(joins, unresolved)`` for every short name in the match files under ``directory``."""
    full = collections.defaultdict(lambda: collections.defaultdict(set))   # team -> full name -> seasons
    units = collections.defaultdict(set)                                   # name -> units started in
    used = collections.Counter()                                           # (team, full name) -> appearances
    short = collections.defaultdict(list)          # (team, short name) -> [(season, squad names, unit)]
    for path in sorted(Path(directory).glob("*.json")):
        for match in _matches(json.loads(path.read_text(encoding="utf-8"))):
            date = str(match.get("date") or "")
            if not re.match(r"(18|19|20)\d\d-\d\d", date):
                continue
            season = _season(date)
            for team, _, block in _sides(match):
                lineup = block.get("lineup") or {}
                squad = {p["name"] for p in lineup.values() if p.get("name")}
                for jersey, player in lineup.items():
                    name = player.get("name")
                    if not name:
                        continue
                    unit = _UNITS.get(int(jersey)) if str(jersey).isdigit() else None
                    if _kind(name) == "full":
                        full[team][name].add(season)
                        used[team, name] += 1
                        units[name].add(unit)
                    else:
                        short[team, name].append((season, squad, unit))

    joins, unresolved = [], []
    for (team, name), appearances in sorted(short.items()):
        key, kind = _fold(name), _kind(name)
        if not key:
            continue
        # Split into runs with no gap of more than one season, so a later namesake is judged separately.
        runs: list[list[int]] = []
        for season in sorted({a[0] for a in appearances}):
            if runs and season - runs[-1][-1] <= 2:
                runs[-1].append(season)
            else:
                runs.append([season])
        for run in runs:
            here = [a for a in appearances if a[0] in run]
            found = collections.defaultdict(list)          # folded name -> spellings of it
            for other, seasons in full[team].items():
                parts = _fold(other)
                if kind == "initial":
                    same = len(parts) > 1 and parts[0][0] == key[0] and parts[1:] == key[1:]
                else:
                    same = any(parts[k:] == key for k in range(1, len(parts)))
                if same and any(abs(x - y) <= 1 for x in seasons for y in run):
                    found[tuple(parts)].append(other)
            # Accents and capitals apart, two spellings are one player: keep the commoner.
            candidates = [max(v, key=lambda n: (used[team, n], n)) for v in found.values()]
            row = {"team": team, "name": name, "first_season": run[0], "last_season": run[-1], "kind": kind,
                   "appearances": len(here), "candidates": sorted(candidates)}
            if len(candidates) != 1:
                row["reason"] = "several full names" if candidates else "no full name at this team"
                unresolved.append(row)
                continue
            other = candidates[0]
            starts = [a[2] for a in here if a[2]]
            spellings = set(next(iter(found.values())))
            if any(spellings & a[1] for a in here):
                row["reason"] = "both in one squad"
            elif starts and sum(any(u in units[n] for n in spellings) for u in starts) / len(starts) < MIN_POSITION_MATCH:
                row["reason"] = "different positions"
            if "reason" in row:
                unresolved.append(row)
            else:
                del row["candidates"]
                joins.append({**row, "full": other})
    return joins, unresolved


def _spelling_key(name: str) -> str:
    """Letters and digits only: accents, capitals, hyphens, apostrophes, stops and spaces don't count."""
    decomposed = unicodedata.normalize("NFKD", name)
    return "".join(c for c in decomposed.casefold()
                   if c.isalnum() and c != "\u02bb" and not unicodedata.combining(c))


def _preferred(spellings: list[str], used: collections.Counter) -> str:
    """Not in block capitals; with accents or apostrophes if that is a usual spelling; otherwise the commonest."""
    plain = [n for n in spellings if not any(len(p) > 2 and p.isupper() for p in n.split())] or spellings
    # "Shota matsuoka" is a slip; a short particle ("del Fava") is not.
    plain = [n for n in plain if not (n.split()[-1][0].islower()
                                      or len(n.split()[0]) > 3 and n.split()[0][0].islower())] or plain
    total = sum(used[n] for n in spellings)
    accented = [n for n in plain if (not n.isascii() or "'" in n) and used[n] >= MIN_ACCENTED_SHARE * total]
    return max(accented or plain, key=lambda n: (used[n], n))


def propose_spellings(directory: Path) -> tuple[list[dict], list[list[str]]]:
    """Return ``(joins, unresolved)`` for full names that differ only in accents, capitals, punctuation or spacing."""
    used: collections.Counter = collections.Counter()
    teams = collections.defaultdict(lambda: collections.defaultdict(set))   # name -> team -> seasons
    days = collections.defaultdict(lambda: collections.defaultdict(set))    # name -> date -> teams
    units = collections.defaultdict(set)
    matches = collections.defaultdict(set)                                  # name -> matches played
    for path in sorted(Path(directory).glob("*.json")):
        for number, match in enumerate(_matches(json.loads(path.read_text(encoding="utf-8")))):
            date = str(match.get("date") or "")
            if not re.match(r"(18|19|20)\d\d-\d\d", date):
                continue
            for team, _, block in _sides(match):
                for jersey, player in (block.get("lineup") or {}).items():
                    name = player.get("name")
                    if not name or len(name.split()) < 2 or _kind(name) != "full":
                        continue
                    used[name] += 1
                    teams[name][team].add(_season(date))
                    days[name][date[:10]].add(team)
                    matches[name].add((path.name, number))
                    if str(jersey).isdigit() and int(jersey) in _UNITS:
                        units[name].add(_UNITS[int(jersey)])

    def same_player(a: str, b: str) -> bool:
        if matches[a] & matches[b]:
            return False
        if any(days[a][d] != days[b][d] for d in days[a].keys() & days[b].keys()):
            return False
        # Capitals are only a source's style, and names spelt identically are already one player.
        if a.casefold() == b.casefold():
            return True
        if units[a] and units[b] and not units[a] & units[b]:
            return False
        def close(t: str, u: str) -> bool:
            return any(abs(x - y) <= 1 for x in teams[a][t] for y in teams[b][u])

        if any(close(t, t) for t in teams[a].keys() & teams[b].keys()):
            return True
        # Sources for Tests and for clubs often differ, as do two clubs' after a transfer, so no shared team is
        # needed where the position agrees and the careers touch.
        first, last = ({n: f(s for t in teams[n].values() for s in t) for n in (a, b)} for f in (min, max))
        return max(first.values()) - min(last.values()) <= MAX_SEASON_GAP

    groups = collections.defaultdict(list)
    for name in sorted(used):
        groups[_spelling_key(name)].append(name)

    joins, unresolved = [], []
    for spellings in (g for g in groups.values() if len(g) > 1):
        clusters: list[list[str]] = []
        for name in spellings:
            linked = [c for c in clusters if any(same_player(name, other) for other in c)]
            merged = [name] + [n for c in linked for n in c]
            # A clash between any two keeps the clusters apart, however they are linked.
            if any(matches[a] & matches[b] for i, a in enumerate(merged) for b in merged[i + 1:]):
                clusters.append([name])
                continue
            clusters = [c for c in clusters if c not in linked] + [merged]
        if len(clusters) > 1:
            unresolved.append(spellings)
        for cluster in clusters:
            if len(cluster) < 2:
                continue
            full = _preferred(cluster, used)
            sides = sorted({t for n in cluster for t in teams[n]})
            joins.extend({"name": n, "full": full, "teams": sides, "appearances": used[n]}
                         for n in sorted(cluster) if n != full)
    return joins, unresolved


def apply_spellings(directory: Path, rows: list[dict] | None = None, check: bool = False) -> dict[str, int]:
    """Rewrite variant spellings in lineups and scorers.  Returns ``{filename: values changed}``."""
    table = {(t, r["name"]): r["full"] for r in (load_table(SPELLINGS) if rows is None else rows)
             for t in r["teams"]}
    report = {}
    for path in sorted(Path(directory).glob("*.json")):
        text = path.read_text(encoding="utf-8")
        data = json.loads(text)
        changed = 0
        for match in _matches(data):
            squads = {p.get("name") for _, _, block in _sides(match) for p in (block.get("lineup") or {}).values()}
            for team, _, block in _sides(match):
                players = list((block.get("lineup") or {}).values())
                for player in players:
                    full = table.get((team, player.get("name")))
                    if full and full not in squads:
                        player["name"] = full
                        changed += 1
                # A scorer spelt differently from the lineup would not be matched to the player.
                lineup = {_spelling_key(p["name"]): p["name"] for p in players if p.get("name")}
                for event in block.get("scores") or []:
                    who = event.get("player")
                    full = table.get((team, who)) or (lineup.get(_spelling_key(who)) if who else None)
                    if full and full != who:
                        event["player"] = full
                        changed += 1
        if changed:
            report[path.name] = changed
            if not check:
                path.write_text(_dump(data, text), encoding="utf-8")
    return report


def load_table(path: Path = TABLE) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []


def _rename_match(match: dict, table: dict) -> collections.Counter:
    changed: collections.Counter = collections.Counter()
    date = str(match.get("date") or "")
    if not re.match(r"(18|19|20)\d\d-\d\d", date):
        return changed
    season = _season(date)
    for team, _, block in _sides(match):
        lineup = block.get("lineup") or {}
        squad = {p["name"] for p in lineup.values() if p.get("name")}
        renamed = {}
        for player in lineup.values():
            old = player.get("name")
            for row in table.get((team, old), []):
                if row["first_season"] <= season <= row["last_season"] and row["full"] not in squad:
                    player["name"] = renamed[old] = row["full"]
                    changed[old, row["full"]] += 1
                    break
        # Scorers written the same short way belong to the same player.
        for event in block.get("scores") or []:
            if event.get("player") in renamed:
                event["player"] = renamed[event["player"]]
    return changed


def _dump(data, like: str) -> str:
    """Serialise ``data`` in the layout of the file it came from, so the diff shows only renamed players."""
    original = json.loads(like)
    for indent in (2, 1, 4, None):
        for ascii_ in (True, False):
            for end in ("", "\n"):
                if json.dumps(original, indent=indent, ensure_ascii=ascii_) + end == like:
                    return json.dumps(data, indent=indent, ensure_ascii=ascii_) + end
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def apply_table(directory: Path, rows: list[dict] | None = None, check: bool = False) -> dict[str, int]:
    """Rewrite short names in the match files.  Returns ``{filename: appearances renamed}``; safe to re-run."""
    table = collections.defaultdict(list)
    for row in load_table() if rows is None else rows:
        table[row["team"], row["name"]].append(row)
    report = {}
    for path in sorted(Path(directory).glob("*.json")):
        text = path.read_text(encoding="utf-8")
        data = json.loads(text)
        changed = sum((sum(_rename_match(m, table).values()) for m in _matches(data)), 0)
        if changed:
            report[path.name] = changed
            if not check:
                path.write_text(_dump(data, text), encoding="utf-8")
    return report
