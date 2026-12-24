#!/usr/bin/env python3
"""Fill blank (or junk, e.g. "23px") team names in international match files.

The Wikipedia scraper takes the team name from a flag icon's alt text, which is
sometimes empty, so some international sides have ``"team": ""``.  Those sides
nearly always have a lineup, and the players of a national side keep appearing
for it, so the missing name is inferred by majority vote of the players'
national-team appearances in the rest of the data.

A side is only filled when the vote is clear: at least ``--min-votes`` players
vote for one nation and the runner-up has at most a third as many.  The home and
away sides of a match must also resolve to different nations.  Anything else is
reported and left alone.

    python scripts/fill_international_team_names.py [--write] [--json-dir json]
"""
import argparse
import collections
import glob
import json
import os
import re

INTL = re.compile(
    r"(internationals|six-nations|rugby-championship|tri-nations|rugby-world-cup|"
    r"home-nations|five-nations|four-nations|autumn-nations|nations-championship|"
    r"historical-internationals|international)"
)
NOT_NATIONAL = {"British & Irish Lions", "Barbarians", "Pacific Islanders", "World XV"}


def is_blank(team):
    return (not team) or bool(re.fullmatch(r"\d+px", str(team)))


def load(path):
    text = open(path, encoding="utf-8").read()
    data = json.loads(text)
    ascii_only = "\\u" in text  # keep each file's existing escaping so the diff stays small
    return data, text.endswith("\n"), ascii_only


def matches_of(data):
    return data.get("matches", []) if isinstance(data, dict) else data


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json-dir", default="json")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--min-votes", type=int, default=8)
    args = ap.parse_args()

    files = sorted(glob.glob(os.path.join(args.json_dir, "*.json")))
    intl_files = [f for f in files if INTL.search(os.path.basename(f))]
    votes = collections.defaultdict(collections.Counter)  # player -> nation -> caps
    loaded = {}
    for f in intl_files:
        loaded[f] = load(f)
        for m in matches_of(loaded[f][0]):
            for side in ("home", "away"):
                team = m[side].get("team")
                if is_blank(team) or team in NOT_NATIONAL:
                    continue
                for p in (m[side].get("lineup") or {}).values():
                    votes[p["name"]][team] += 1

    surname = collections.defaultdict(collections.Counter)  # surname -> nation -> caps
    for name, c in votes.items():
        for nation, n in c.items():
            surname[name.split()[-1]][nation] += n

    def from_scorers(side):
        """Fallback for sides without a lineup: vote by the scorers' surnames."""
        tally = collections.Counter()
        for e in side.get("scores") or []:
            c = surname.get(str(e.get("player") or "").split(" ")[-1])
            if c and sum(c.values()) >= 3 and c.most_common(1)[0][1] >= 0.9 * sum(c.values()):
                tally[c.most_common(1)[0][0]] += 1
        top = tally.most_common(2)
        if top and top[0][1] >= 3 and (len(top) == 1 or top[1][1] == 0):
            return top[0][0]
        return None

    def infer(side):
        if not side.get("lineup"):
            return from_scorers(side)
        tally = collections.Counter()
        for p in (side.get("lineup") or {}).values():
            if votes.get(p["name"]):
                tally[votes[p["name"]].most_common(1)[0][0]] += 1
        top = tally.most_common(2)
        if not top or top[0][1] < args.min_votes:
            return None
        if len(top) > 1 and top[1][1] * 3 > top[0][1]:
            return None
        return top[0][0]

    filled = skipped = 0
    for f in intl_files:
        data, nl, asc = loaded[f]
        changed = False
        for m in matches_of(data):
            blank = [s for s in ("home", "away") if is_blank(m[s].get("team"))]
            if not blank:
                continue
            guess = {s: infer(m[s]) for s in blank}
            other = [m[s]["team"] for s in ("home", "away") if s not in blank]
            ok = all(guess.values()) and len(set(list(guess.values()) + other)) == 2 and all(
                g not in other for g in guess.values()
            )
            if len(blank) == 1 and guess[blank[0]] and guess[blank[0]] not in other:
                ok = True
            if ok:
                for s, g in guess.items():
                    m[s]["team"] = g
                    filled += 1
                changed = True
            else:
                skipped += len(blank)
                print(f"unresolved: {os.path.basename(f)} {m['date'][:10]} {m.get('stadium','')} {guess}")
        if changed and args.write:
            with open(f, "w", encoding="utf-8") as fh:
                fh.write(json.dumps(data, indent=2, ensure_ascii=asc) + ("\n" if nl else ""))
    print(f"filled {filled} sides, left {skipped}")


if __name__ == "__main__":
    main()
