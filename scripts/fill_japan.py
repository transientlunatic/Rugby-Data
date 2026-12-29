#!/usr/bin/env python
"""Fill Japanese league matches from top-league.jp and league-one.jp.

    python scripts/fill_japan.py --cache /tmp/japan-cache [--check]

Pages are cached, so a re-run only downloads what is new.  Top League matches go to ``japan-top-league-*`` (and the
second-tier Top Challenge to ``japan-top-challenge-*``), replacing the score-only rows there.  League One matches not
already held -- chiefly Divisions 2 and 3 -- go to ``japan-league-one-division-N-*``.
"""
from __future__ import annotations

import argparse
import collections
import concurrent.futures
import datetime
import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rugby import player_names  # noqa: E402
from rugby.scrapers import japan  # noqa: E402
from rugby.team_names import canonical_team_name  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent / "json"
NAMES = Path(japan.__file__).with_name("japan_names.json")
TOP_LEAGUE_SEASONS = range(2003, 2021)
LEAGUE_ONE_SEASONS = range(2021, datetime.date.today().year + 1)
# The same person under a fuller or misspelt name in the Japanese records.
ALIASES = {
    "Albert Alfred Anae": "Albert Anae", "Amanaki Taiyo Lotoahea": "Amanaki Lotoahea",
    "Colin Raijin Bourke": "Colin Bourke", "Edward Quirk": "Ed Quirk", "James Shillcock": "Jamie Shillcock",
    "Joseph Gavigan": "Joe Gavigan", "Joseph Wilson Vaka": "Joseph Vaka",
    "Keiran Anthony Arterea Black": "Kieran Black", "Kouta Matsushima": "Kotaro Matsushima",
    "Luteru Elric Laulala": "Luteru Laulala", "Matthew Philip": "Matt Philip", "Micthell Hunt": "Mitchell Hunt",
    "Mitchell Chapman": "Mitch Chapman", "Nicholas Ealey": "Nick Ealey",
    "Pieter Lappies Labuschagne": "Pieter Labuschagne", "Piter-Steph du Toit": "Pieter-Steph du Toit",
    "Sam Kieron Jeffries": "Sam Jeffries", "Sam Phillip Jeffries": "Sam Jeffries",
    "Seung-hyuk Lee": "Seunghyuk Lee", "Seung-sin Lee": "Seungsin Lee", "Samiu Kaufusi Vahafolau": "Samiu Vahafolau",
    "Sione Likuata Teaupa": "Sione Teaupa", "Joseph Tupe": "Joe Tupe", "Joshua Basham": "Josh Basham", "Joshua Bekhuis": "Josh Bekhuis",
    "Thompson Luke": "Luke Thompson", "Timothy Bond": "Tim Bond", "Tony Eion Brown": "Tony Brown",
}

PREFERRED = {"Ma'ama Molitika", "Miracle Faiʻilagi", "Seungsin Lee", "Seunghyuk Lee", "Toetuʻu Taufa"}


def fetch(url: str, path: Path) -> str:
    if not path.exists():
        for attempt in range(4):
            try:
                path.write_bytes(urllib.request.urlopen(url, timeout=40).read())
                time.sleep(0.4)
                break
            except urllib.error.HTTPError as error:
                if error.code == 404:
                    path.write_bytes(b"")
                    break
            except OSError:
                pass
            time.sleep(3 * (attempt + 1))
        else:
            raise RuntimeError(f"could not fetch {url}")
    return path.read_text(encoding="utf-8")


def fetch_all(jobs: list[tuple[str, Path]]) -> list[str]:
    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        return list(pool.map(lambda job: fetch(*job), jobs))


def side(team: str, score: int, lineup: dict, events: list) -> dict:
    return {"team": team, "score": score, "lineup": lineup, "scores": japan.reconcile(events, score)}


def top_league(cache: Path) -> list[tuple[str, dict]]:
    games = []
    for season in TOP_LEAGUE_SEASONS:
        page = fetch(f"{japan.TOP_LEAGUE}/schedule/{season}/", cache / f"s{season}.html")
        for game in japan.top_league_index(page):
            if not any(word in game["competition"] for word in japan.EXHIBITION) \
                    and all(t in japan.TEAMS for t in game["teams"]):
                games.append({**game, "season": season})
    pages = fetch_all([(f"{japan.TOP_LEAGUE}/schedule/detail/{g['id']}/", cache / f"m{g['id']}.html") for g in games])

    # One profile page per name is enough: ids are issued afresh each season.
    ids = collections.defaultdict(set)
    for page in pages:
        for ident, name in japan.top_league_players(page).items():
            ids["".join(name.split())].add(ident)
    roman = {}
    for name, idents in ids.items():
        held = [i for i in idents if (cache / f"p{i}.html").exists() and (cache / f"p{i}.html").stat().st_size]
        for ident in held or sorted(idents, key=int, reverse=True):
            found = japan.profile_name(fetch(f"{japan.TOP_LEAGUE}/player/profile/{ident}/", cache / f"p{ident}.html"))
            if found:
                roman[name] = found[1]
                break

    # Pages that have gone, or lack a Roman form: names taken from League One's two languages, or by hand.
    for name, spelling in json.loads(NAMES.read_text(encoding="utf-8")).items():
        roman.setdefault("".join(name.split()), spelling)

    out = []
    for game, page in zip(games, pages):
        season = game["season"]
        label = f"{season}-{season + 1}"
        competition = "japan-top-challenge" if "チャレンジ" in game["competition"] else "japan-top-league"
        year = season if game["month"] >= 5 else season + 1
        stated = re.search(r"(20\d\d)/(\d\d)/(\d\d)\([^)]\)", page)
        date = "-".join(stated.groups()) if stated else f"{year}-{game['month']:02d}-{game['day']:02d}"
        names = {i: roman.get("".join(n.split()), n) for i, n in japan.top_league_players(page).items()}
        lineups, events = japan.top_league_lineups(page, names) if page else ([{}, {}], [[], []])
        teams = [japan.TEAMS[t] for t in game["teams"]]
        match = {"date": f"{date}T{(game['kickoff'] or '12:00').zfill(5)}:00",
                 "home": side(teams[0], game["score"][0], lineups[0], events[0]),
                 "away": side(teams[1], game["score"][1], lineups[1], events[1]),
                 "source": f"{japan.TOP_LEAGUE}/schedule/detail/{game['id']}/"}
        out.append((f"{competition}-{label}", match))
    return out


def league_one(cache: Path) -> list[tuple[str, dict]]:
    index = {}
    for season in LEAGUE_ONE_SEASONS:
        page = fetch(f"{japan.LEAGUE_ONE}/schedule/?year={season}", cache / f"lo-s{season}-{datetime.date.today()}.html")
        for block in page.split('<div class="c-schedule">')[1:]:
            title, match = re.search(r'<h3 class="ttl">(.*?)</h3>', block, re.S), re.search(r"/en/match/(\d+)", block)
            if title and match:
                index[match.group(1)] = (season, japan.text(title.group(1)))
    pages = fetch_all([(f"{japan.LEAGUE_ONE}/match/{i}", cache / f"lo-m{i}.html") for i in index])

    out = []
    for (ident, (season, title)), page in zip(index.items(), pages):
        record = japan.league_one_match(page)
        score = re.search(r'<div class="total"><p class="home">\s*(\d+).*?<p class="away">\s*(\d+)', page, re.S)
        day = re.search(r"<title>.*?(\d\d)\.(\d\d)\.(20\d\d)", page)
        if not (record and score and day and record["lineups"][0]):
            continue
        kickoff = re.search(r'<p class="info">.*?(\d\d:\d\d)', page, re.S)
        final = [int(s) for s in score.groups()]
        if final == [0, 0]:
            continue
        teams = [canonical_team_name(t) for t in record["teams"]]
        division = re.search(r"DIVISION\s*([123])|\bD([123]) Placement", title, re.I)
        competition = "japan-league-one"
        if division and "Relegation" not in title and (division.group(1) or division.group(2)) != "1":
            competition += f"-division-{division.group(1) or division.group(2)}"
        match = {"date": f"{day.group(3)}-{day.group(2)}-{day.group(1)}T{kickoff.group(1) if kickoff else '12:00'}:00",
                 "home": side(teams[0], final[0], record["lineups"][0], record["events"][0]),
                 "away": side(teams[1], final[1], record["lineups"][1], record["events"][1]),
                 "source": f"{japan.LEAGUE_ONE}/match/{ident}"}
        out.append((f"{competition}-{season}-{season + 1}", match))
    return out


def load(path: Path) -> list:
    data = json.loads(path.read_text(encoding="utf-8"))
    return data.get("matches", []) if isinstance(data, dict) else data


def players(match: dict):
    for s in ("home", "away"):
        yield from (match[s].get("lineup") or {}).values()


def unify_names(check: bool) -> int:
    """Give each player in the Japanese files the spelling used elsewhere in the repository.

    Spellings differing only in accents, capitals, spacing or punctuation are joined, then different romanisations of
    one Japanese name, never two names that appear in the same match.  Other files are not touched.
    """
    inside, outside, together = collections.Counter(), collections.Counter(), collections.defaultdict(set)
    files = {}
    for path in sorted(ROOT.glob("*.json")):
        japanese = path.name.startswith("japan-")
        matches = load(path)
        if japanese:
            files[path] = matches
        for number, match in enumerate(matches):
            if not isinstance(match.get("home"), dict):
                continue
            for player in players(match):
                name = player.get("name")
                if name:
                    name = ALIASES.get(japan.tidy_name(name), japan.tidy_name(name)) if japanese else name
                    (inside if japanese else outside)[name] += 1
                    together[name].add((path.name, number))

    # Spellings already reviewed for the whole repository take precedence.
    reviewed = PREFERRED | {row["full"] for row in player_names.load_table(player_names.SPELLINGS)}

    def rank(name: str) -> tuple:
        proper = name != name.upper() and not any(w.islower() and len(w) > 3 for w in name.split())
        return proper, name in reviewed, outside[name], inside[name], name

    spelling = {name: name for name in inside}
    for key in (japan.name_key, japan.romaji_key):
        groups = collections.defaultdict(set)
        for name in set(outside) | set(spelling.values()):
            groups[key(name)].add(name)
        for name, current in spelling.items():
            best = max(groups[key(current)], key=rank)
            if best != current and not (together[best] & together[current]):
                spelling[name] = best

    changed = 0
    for path, matches in files.items():
        dirty = False
        for match in matches:
            for s in ("home", "away"):
                for entry, field in [(p, "name") for p in match[s].get("lineup", {}).values()] + \
                        [(e, "player") for e in match[s].get("scores", [])]:
                    old = entry.get(field)
                    if not old or old == "Penalty try":
                        continue
                    tidied = ALIASES.get(japan.tidy_name(old), japan.tidy_name(old))
                    new = spelling.get(tidied, tidied)
                    if new != old:
                        entry[field], dirty = new, True
                        changed += 1
        if dirty and not check:
            save(path, matches)
    return changed


def save(path: Path, matches: list) -> None:
    path.write_text(json.dumps(matches, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def merge(records: list, check: bool) -> collections.Counter:
    """Replace held rows for the same fixture (within a day) and add the rest."""
    files = {p.stem: load(p) for p in sorted(ROOT.glob("japan-*.json"))}
    day = lambda m: datetime.date.fromisoformat(m["date"][:10])  # noqa: E731
    for matches in files.values():
        for match in matches:
            for s in ("home", "away"):
                match[s]["team"] = canonical_team_name(match[s]["team"])
    held, held_by_team = collections.defaultdict(list), collections.defaultdict(list)
    for stem, matches in files.items():
        for match in matches:
            held[frozenset((match["home"]["team"], match["away"]["team"]))].append((stem, match))
            for s in ("home", "away"):
                held_by_team[match[s]["team"]].append((stem, match))
    report, changed, new = collections.Counter(), set(), collections.defaultdict(list)
    for stem, match in records:
        pair = frozenset((match["home"]["team"], match["away"]["team"]))
        near = [(s, m) for s, m in held[pair] if abs((day(m) - day(match)).days) <= 1]
        if not near:  # an older source naming one side wrongly: same day, same score, one team in common
            near = [(s, m) for team in pair for s, m in held_by_team[team]
                    if m["date"][:10] == match["date"][:10] and not list(players(m))
                    and [m[k]["score"] for k in ("home", "away")] == [match[k]["score"] for k in ("home", "away")]]
        if not near:
            new[stem].append(match)
            report["added"] += 1
            continue
        where, old = near[0]
        # League One rows already came from this source, so only rows without a lineup are replaced.
        if list(players(old)):
            report["kept"] += 1
            continue
        files[where][next(i for i, m in enumerate(files[where]) if m is old)] = match
        old_pair = frozenset((old["home"]["team"], old["away"]["team"]))
        held[old_pair] = [(s, m) for s, m in held[old_pair] if m is not old]
        for team in old_pair:
            held_by_team[team] = [(s, m) for s, m in held_by_team[team] if m is not old]
        changed.add(where)
        report["replaced"] += 1
    for stem, matches in new.items():
        files.setdefault(stem, []).extend(matches)
        changed.add(stem)
    if not check:
        for stem in changed:
            files[stem].sort(key=lambda m: m["date"])
            save(ROOT / f"{stem}.json", files[stem])
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--check", action="store_true", help="report without writing")
    args = parser.parse_args()
    args.cache.mkdir(parents=True, exist_ok=True)
    records = top_league(args.cache) + league_one(args.cache)
    print(dict(merge(records, args.check)))
    print(f"{unify_names(args.check)} names respelt")
    unknown = sorted({p["name"] for _, m in records for p in players(m) if not p["name"].isascii()
                      and re.search(r"[぀-鿿]", p["name"])})
    print(f"{len(unknown)} names without a Roman form: {unknown[:20]}")


if __name__ == "__main__":
    main()
