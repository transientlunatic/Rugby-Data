"""Match records from the official Japanese league sites.

* Top League (2003-04 to 2021): top-league.jp.  Records are in Japanese; player profile pages give each name in
  Roman letters.
* League One (2022 on): league-one.jp/en.

The parsers take page text and return data in the repository's match format.  Fetching, naming and merging are in
``scripts/fill_japan.py``.
"""
from __future__ import annotations

import html
import re
import unicodedata

TOP_LEAGUE = "https://www.top-league.jp"
LEAGUE_ONE = "https://league-one.jp/en"

# Japanese names as used on top-league.jp, including sponsor and former names.
TEAMS = {
    "サントリー": "Tokyo Sungoliath", "サンゴリーサンゴリアス": "Tokyo Sungoliath",
    "NEC": "Green Rockets", "NECグリーンロケッツ": "Green Rockets",
    "神戸製鋼": "Kobe Steelers", "リコー": "Black Rams Tokyo", "クボタ": "Kubota Spears",
    "東芝": "Toshiba Brave Lupus", "東芝府中": "Toshiba Brave Lupus", "東芝ブレイブルーパス": "Toshiba Brave Lupus",
    "近鉄": "Hanazono Liners", "ＮＴＴコム": "NTT Shining Arcs", "ＮＴＴコミ": "NTT Shining Arcs",
    "パナソニック": "Saitama Wild Knights", "三洋電機": "Saitama Wild Knights",
    "ヤマハ": "Shizuoka BlueRevs", "ヤマハ発動機": "Shizuoka BlueRevs",
    "トヨタ": "Toyota Verblitz", "トヨタ自動車": "Toyota Verblitz", "キヤノン": "Yokohama Canon Eagles",
    "NTTドコモ": "NTT DoCoMo Red Hurricanes",
    "サニックス": "Munakata Sanix Blues", "宗像サニックス": "Munakata Sanix Blues",
    "豊田織機": "Shuttles Aichi", "豊田自動織": "Shuttles Aichi", "豊田自動織機": "Shuttles Aichi",
    "九州電力": "Kyuden Voltex", "Honda": "Mie Heat", "ホンダ": "Mie Heat",
    "コカ･コー": "Coca-Cola Red Sparks", "コカ・コー": "Coca-Cola Red Sparks", "コカ･コーラ": "Coca-Cola Red Sparks",
    "コカコーラ": "Coca-Cola Red Sparks", "コカ･コーラウエスト": "Coca-Cola Red Sparks",
    "コカ・コーラW": "Coca-Cola Red Sparks", "CCRS": "Coca-Cola Red Sparks",
    "三菱重工": "Mitsubishi DynaBoars", "三菱重工相": "Mitsubishi DynaBoars", "三菱重工相模原": "Mitsubishi DynaBoars",
    "三菱相模原": "Mitsubishi DynaBoars", "三菱重工長": "Mitsubishi Nagasaki",
    "IBM": "IBM Big Blue", "ワールド": "World Fighting Bull", "セコム": "Secom Rugguts",
    "日野": "Hino Red Dolphins", "日野自動車": "Hino Red Dolphins", "日野レッドドルフィンズ": "Hino Red Dolphins",
    "マツダ": "Hiroshima Skyactivs", "横河": "Yokogawa Musashino Atlastars", "横河電機": "Yokogawa Musashino Atlastars",
    "中国電力": "Chugoku Red Regulions", "中部電力": "Chubu Electric Power",
    "釜石": "Kamaishi Seawaves", "釜石SW": "Kamaishi Seawaves", "大阪府警": "Osaka Police",
    "栗田工業": "Kurita Water Gush", "清水建設BS": "Shimizu Blue Sharks", "東ガス": "Tokyo Gas",
    "ＮＴＴ東": "NTT East", "JR九州": "JR Kyushu Thunders", "ヒトコム サンウルブズ": "Sunwolves",
}
# Exhibition sides: matches involving them are not collected.
EXHIBITION = ("オールスター", "DREAM MATCH", "チャリティ")
VALUES = {"Try": 5, "Conversion": 2, "Penalty": 3, "Drop goal": 3, "Penalty try": 5,
          "Missed conversion": 0, "Missed penalty": 0, "Missed drop goal": 0}
_TOP_LEAGUE_EVENTS = {"try": "Try", "goal": "Conversion", "gx": "Missed conversion", "pg": "Penalty",
                      "pgx": "Missed penalty", "dg": "Drop goal", "dgx": "Missed drop goal", "pt": "Penalty try"}
_LEAGUE_ONE_EVENTS = {"try": "Try", "conversion_goal": "Conversion", "penalty_goal": "Penalty",
                      "drop_goal": "Drop goal", "penalty_try": "Penalty try"}


def text(fragment: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragment)).split())


def name_key(name: str) -> str:
    """A name without accents, capitals, spacing or punctuation."""
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z]", "", plain.lower()) or name


def romaji_key(name: str) -> str:
    """``name_key`` with the ways of romanising one Japanese sound folded together ("Goushi", "Goshi")."""
    key = name_key(name)
    for long, short in (("syo", "sho"), ("syu", "shu"), ("sya", "sha"), ("ou", "o"), ("oo", "o"), ("uu", "u"),
                        ("oh", "o"), ("mp", "np"), ("mb", "nb")):
        while long in key:
            key = key.replace(long, short)
    return key


def tidy_name(name: str) -> str:
    """Collapse spaces, drop captaincy marks and write block capitals in title case."""
    name = " ".join(re.sub(r"[（(]\s*(?:C|GC|Capt)\s*[）)]", " ", name).split())
    if name.islower():
        name = name.title()
    words = name.split()
    shouting = not any(c.islower() for c in name)
    out = []
    for word in words:
        if word.isupper() and (len(word) > 2 or (shouting and len(word) == 2 and word[1] in "AEIOUY")):
            word = "-".join("'".join(p.capitalize() for p in part.split("'")) for part in word.split("-"))
            if word.startswith("Mc") and len(word) > 3:
                word = "Mc" + word[2:].capitalize()
        out.append(word)
    particles = ("van", "der", "den", "de", "du", "le", "la", "von", "da", "dos", "ten", "ter")
    return " ".join(w if i == 0 or not w.islower() or w in particles else w[0].upper() + w[1:]
                    for i, w in enumerate(out))


def _player(name: str, starter: bool) -> dict:
    return {"name": name, "on": [0] if starter else [], "off": [], "reds": [], "yellows": []}


def profile_name(page: str) -> tuple[str, str] | None:
    """``(Japanese name, Roman name)`` from a top-league.jp player page."""
    found = re.search(r'<h1 class="hl1">(.*?)<span class="english_name">(.*?)</span>', page, re.S)
    if not found or not text(found.group(2)):
        return None
    roman = text(found.group(2))
    if re.search("[A-Za-z]", roman):
        roman = re.sub("[・･]", " ", roman)
    return text(found.group(1)), tidy_name(roman)


def top_league_index(page: str) -> list[dict]:
    """The matches listed on a top-league.jp season schedule page."""
    games, competition = [], None
    for found in re.finditer(r'class="hl2"><a href="/schedule/convention/\d+/">([^<]*)'
                             r'|<tr id="game-(\d+)">(.*?)</tr>', page, re.S):
        if found.group(1) is not None:
            competition = found.group(1).strip()
            continue
        row = found.group(3)
        day = re.search(r'class="date">(\d\d)/(\d\d)<', row)
        kickoff = re.search(r'class="kickoff"[^>]*>(\d\d?:\d\d)', row)
        teams = [text(x) for x in re.findall(r'<span class="name">([^<]*)', row)]
        score = re.findall(r'class="(?:home|away) point">(\d+)<', row)
        if len(teams) == 2 and len(score) == 2 and day:
            games.append({"id": found.group(2), "competition": competition, "teams": teams,
                          "score": [int(s) for s in score], "month": int(day.group(1)), "day": int(day.group(2)),
                          "kickoff": kickoff.group(1) if kickoff else None})
    return games


def top_league_players(page: str) -> dict[str, str]:
    """``{profile id: Japanese name}`` for everyone on a match page."""
    return {i: text(n) for i, n in re.findall(r'<a href="/player/profile/(\d+)/"[^>]*>([^<]*)<', page)}


def _score_events(events: list[dict], final: int) -> list[dict]:
    """The events if they add up to the final score (penalty tries are 5 or 7 by era), else nothing."""
    for penalty_try in (5, 7):
        valued = [{**e, "value": penalty_try if e["type"] == "Penalty try" else VALUES[e["type"]]} for e in events]
        if sum(e["value"] for e in valued) == final:
            return valued
    return []


def top_league_lineups(page: str, names: dict[str, str]) -> tuple[list[dict], list[list[dict]]]:
    """Lineups and raw scoring events, ``[home, away]``, from a top-league.jp match page.

    ``names`` maps profile ids to Roman names.  The timeline restarts the clock for the second half.
    """
    lineups, ids = [{}, {}], {}
    sides = page.split('<div class="away">', 1) if '<div class="member">' in page else ["", ""]
    sides = [sides[0].split('<div class="member">')[-1], sides[-1].split('<div class="information">')[0]]
    for side, block in enumerate(sides):
        for i, shirt, ident in re.findall(
                r'<tr>(?:<td class="position">[^<]*</td>)()<td class="number">(\d+)</td>'
                r'<td id="player-(\d+)"', block):
            del i
            if names[ident] == "テストテスト":  # a test entry left on the site
                continue
            lineups[side][shirt] = _player(names[ident], int(shirt) <= 15)
            ids[ident] = (side, shirt)

    events: list[list[dict]] = [[], []]
    timeline = page.split('<div class="member">')[0]
    offset, last = 0, 0
    for row in re.findall(r"<tr>(.*?)</tr>", timeline, re.S):
        if 'class="half"' in row:
            if "前半" in row:
                offset = 40
            continue
        clock = re.search(r'class="time">(\d+)', row)
        if not clock:
            continue
        minute = int(clock.group(1))
        minute += offset if minute + offset <= 100 else 0
        last = max(last, minute)
        for where, kind, cell in re.findall(r'<td class="(home|away)([^"]*)">(.*?)</td>', row, re.S):
            side, kind = 0 if where == "home" else 1, kind.strip()
            players = re.findall(r'/player/profile/(\d+)/', cell)
            if kind == "change":
                for way, ident in re.findall(r'<p class="([oi])"><a href="/player/profile/(\d+)/"', cell):
                    if ident in ids:
                        s, shirt = ids[ident]
                        lineups[s][shirt]["off" if way == "o" else "on"].append(minute)
            elif kind in ("yellow", "red"):
                for ident in players:
                    if ident in ids:
                        s, shirt = ids[ident]
                        lineups[s][shirt]["yellows" if kind == "yellow" else "reds"].append(minute)
                        if kind == "red":
                            lineups[s][shirt]["off"].append(minute)
            elif kind in _TOP_LEAGUE_EVENTS:
                who = names.get(players[0]) if players else None
                events[side].append({"minute": minute, "type": _TOP_LEAGUE_EVENTS[kind],
                                     "player": who or "Penalty try"})
    return lineups, events


def league_one_match(page: str) -> dict | None:
    """Teams, score, date, lineups and raw scoring events from a league-one.jp match page."""
    # "<title>" carries the fixture; the lineup headings carry the full team names.
    parts = page.split(">STARTING LINEUP<")
    if len(parts) != 3:
        return None
    teams = [text(re.findall(r'<h3 class="c-title-5">(.*?)</h3>', p, re.S)[-1]) for p in parts[:2]]
    lineups, ids = [{}, {}], {}
    for side in (0, 1):
        block = parts[side + 1].split('<h3 class="c-title-5">')[0].split('class="match-progress')[0]
        for shirt, ident, name in re.findall(
                r'<li id="[a-z](\d+)"><a href="/en/player/(\d+)">\s*(.*?)\s*<br', block, re.S):
            lineups[side][shirt] = _player(tidy_name(text(name)), int(shirt) <= 15)
            ids[ident] = (side, shirt)

    events: list[list[dict]] = [[], []]
    offset = 0
    for row in page.split('<div class="match-progress-row"')[1:]:
        row = row.split('<div class="match-progress-icons"')[0]
        if "End of 1st Half" in row:
            offset = 40
            continue
        clock = re.search(r'class="match-progress-time"><span>\s*(\d+)\s*min', row)
        if not clock:
            continue
        minute = int(clock.group(1)) + offset
        halves = re.split(r'<div class="match-progress-time">', row)
        cells = [halves[0], halves[1].split('match-progress-item-right', 1)[-1]]
        for side, cell in enumerate(cells):
            icon = re.search(r"common/match/([a-z_0-9]+)\.svg", cell)
            if not icon:
                continue
            icon = icon.group(1)
            linked = re.findall(r'href="/en/player/(\d+)">\s*(.*?)\s*</a>', cell, re.S)
            found = [ids.get(i) for i, _ in linked]
            if icon in ("change", "tmp_replacements") and len(found) == 2 and all(found):
                (a, off), (b, on) = found
                lineups[a][off]["off"].append(minute)
                lineups[b][on]["on"].append(minute)
                until = re.search(r"~\s*(\d+)min", cell)
                if icon == "tmp_replacements" and until:
                    back = int(until.group(1)) + offset
                    lineups[b][on]["off"].append(back)
                    lineups[a][off]["on"].append(back)
            elif icon in ("yellow_card", "red_card", "leaving"):
                for where in filter(None, found):
                    player = lineups[where[0]][where[1]]
                    if icon != "leaving":
                        player["yellows" if icon == "yellow_card" else "reds"].append(minute)
                    if icon != "yellow_card":
                        player["off"].append(minute)
            else:
                kind = _LEAGUE_ONE_EVENTS.get(icon)
                if icon == "failure":
                    # A miss straight after that side's try is a conversion, otherwise a penalty.
                    previous = events[side][-1] if events[side] else None
                    after_try = previous and previous["type"] in ("Try", "Penalty try") \
                        and minute - previous["minute"] <= 3
                    kind = "Missed conversion" if after_try else "Missed penalty"
                if kind:
                    who = tidy_name(text(linked[0][1])) if linked else "Penalty try"
                    if who.lower() == "penalty try":
                        kind = "Penalty try"
                    events[side].append({"minute": minute, "type": kind, "player": who})
    return {"teams": teams, "lineups": lineups, "events": events}


def reconcile(events: list[dict], final: int) -> list[dict]:
    return _score_events(events, final)
