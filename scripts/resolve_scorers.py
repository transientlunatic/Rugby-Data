"""Make try and kick scorers match the line-ups.  See rugby/scorers.py for the rules.

    python scripts/resolve_scorers.py [--espn] [--check] [--cache DIR]

Without ``--espn`` only the offline fixes (penalty tries and spellings) are made.  With it, surnames shared by two
players in a line-up are looked up in ESPN's play-by-play.
"""
import argparse
import collections
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from rugby.player_names import _dump, _matches, _season  # noqa: E402
from rugby.scorers import fix_penalty_try, lineup_name, plain, settle_shared  # noqa: E402
from rugby.scrapers import espn  # noqa: E402

# Other people are adding data to these.
SKIP = re.compile(r"japan|celtic-200[123]-")


def candidates(lineup: list, scorer: str) -> list:
    """Line-up names the loader would consider for ``scorer``: full name, then initial and surname, then surname."""
    who = " ".join(scorer.replace(".", " ").casefold().split())
    levels = collections.defaultdict(list)
    for name in lineup:
        parts = " ".join(name.replace(".", " ").casefold().split()).split()
        if who == " ".join(parts):
            levels[3].append(name)
            continue
        for k in range(1, len(parts)):
            surname = " ".join(parts[k:])
            if who == f"{parts[0][0]} {surname}":
                levels[2].append(name)
            elif who == surname:
                levels[1].append(name)
    return levels[max(levels)] if levels else []


class Espn:
    def __init__(self, cache: Path):
        self.cache = cache
        cache.mkdir(parents=True, exist_ok=True)

    def _cached(self, key: str, fetch):
        path = self.cache / f"{key}.json"
        if not path.exists():
            path.write_text(json.dumps(fetch()))
        return json.loads(path.read_text())

    def tries(self, comp: str, match: dict):
        """``({"home": tries, "away": tries}, reason)`` with full scorer names, or ``(None, why not)``."""
        config = espn.ESPN_LEAGUES.get(comp) or espn.ESPN_DETAIL_ONLY.get(comp)
        slugs = [config["slug"]] if config else []
        if not slugs and re.search(r"internationals|nations", comp):
            slugs = [289234]
        if not slugs:
            return None, "competition not on ESPN"
        year = int(match["date"][:4])
        why = "no_event"
        for slug in slugs:
            events = []
            for y in (year - 1, year, year + 1) if match["date"][5:7] in ("01", "12") else (year,):
                events += self._cached(f"events-{slug}-{y}", lambda: espn.fetch_events(slug, y))
            unique = list({e["id"]: e for e in events}.values())
            event, why = espn.find_event(match, unique)
            if not event:
                continue
            summary = self._cached(f"summary-{event['id']}", lambda: espn.fetch_summary(slug, event["id"]))
            plays = self._cached(f"plays-{event['id']}", lambda: espn.fetch_plays(slug, event["id"]))
            detail = espn.timeline_detail(summary, plays, match["date"])
            if not detail:
                return None, "no line-ups on ESPN"
            out = {s: [e for e in detail[s]["scores"] if e["type"] == "Try" and e["player"]] for s in detail}
            return (out, "ok") if any(out.values()) else (None, "no play-by-play on ESPN")
        return None, why


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--data-dir", type=Path, default=ROOT / "json")
    ap.add_argument("--espn", action="store_true")
    ap.add_argument("--cache", type=Path, default=Path("/tmp/espn-cache"))
    ap.add_argument("--check", action="store_true", help="write nothing")
    args = ap.parse_args()
    # ESPN refuses the project's usual User-Agent, and requests' own is enough.
    espn.HEADERS = {}
    source = Espn(args.cache) if args.espn else None

    stats, spelt, why_not = collections.Counter(), collections.Counter(), collections.Counter()
    for path in sorted(args.data_dir.glob("*.json")):
        if SKIP.match(path.name):
            continue
        comp = re.sub(r"-\d{4}(-\d{4})?\.json$", "", path.name)
        text = path.read_text(encoding="utf-8")
        data = json.loads(text)
        changed = False
        for match in _matches(data):
            date = str(match.get("date") or "")
            if not re.match(r"(19|20)\d\d-\d\d", date):
                continue
            theirs = None
            for side_name in ("home", "away"):
                side = match.get(side_name) or {}
                lineup = [p["name"] for p in (side.get("lineup") or {}).values() if p.get("name")]
                shared = collections.defaultdict(list)          # surname as written -> tries
                for event in side.get("scores") or []:
                    if fix_penalty_try(side, event, date):
                        stats["penalty tries"] += 1
                        changed = True
                        continue
                    who = str(event.get("player") or "").strip()
                    if not who or not lineup:
                        continue
                    found = candidates(lineup, who)
                    if not found:
                        name = lineup_name(lineup, who)
                        if name:
                            event["player"] = name
                            spelt[who, name] += 1
                            stats[f"respelt ({event['type'].lower()})"] += 1
                            changed = True
                    elif len(found) > 1 and event["type"].lower() == "try":
                        shared[who].append(event)
                for who, events in shared.items():
                    if not source or _season(date) < 2008:
                        why_not["not looked up"] += len(events)
                        continue
                    if theirs is None:
                        theirs = source.tries(comp, match)
                    if theirs[0] is None:
                        why_not[theirs[1]] += len(events)
                        continue
                    named = settle_shared(candidates(lineup, who), events, theirs[0][side_name])
                    for i, name in named.items():
                        events[i]["player"] = name
                        stats["shared surname settled"] += 1
                        changed = True
                    why_not["ESPN does not settle it"] += len(events) - len(named)
        if changed and not args.check:
            path.write_text(_dump(data, text), encoding="utf-8")
    print(dict(stats))
    print("shared surnames left:", dict(why_not))
    for (who, name), n in spelt.most_common():
        print(f"  {n:3d}  {who} -> {name}")


if __name__ == "__main__":
    main()
