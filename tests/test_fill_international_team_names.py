import json
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "fill_international_team_names.py"


def _lineup(prefix, n=15):
    return {str(i): {"name": f"{prefix} Player{i}", "on": [0], "off": [], "reds": [], "yellows": []} for i in range(1, n + 1)}


def _match(date, home, away, hs=10, as_=5):
    return {
        "date": date,
        "home": {"team": home[0], "score": hs, "lineup": _lineup(home[1])},
        "away": {"team": away[0], "score": as_, "lineup": _lineup(away[1])},
    }


def test_blank_sides_are_filled_from_players_caps(tmp_path):
    known = [_match(f"2019-0{i}-01", ("France", "Fr"), ("Italy", "It")) for i in range(1, 4)]
    blank = _match("2021-11-06", ("", "Fr"), ("23px", "It"))
    (tmp_path / "end-of-year-internationals-2019-2020.json").write_text(json.dumps(known, indent=2) + "\n")
    f = tmp_path / "end-of-year-internationals-2021-2022.json"
    f.write_text(json.dumps([blank], indent=2) + "\n")
    subprocess.run([sys.executable, str(SCRIPT), "--json-dir", str(tmp_path), "--write"], check=True)
    out = json.loads(f.read_text())[0]
    assert (out["home"]["team"], out["away"]["team"]) == ("France", "Italy")


def test_unclear_sides_are_left_alone(tmp_path):
    known = [_match("2019-01-01", ("France", "Fr"), ("Italy", "It"))]
    blank = _match("2021-11-06", ("", "Zz"), ("", "Yy"))  # players never capped before
    (tmp_path / "end-of-year-internationals-2019-2020.json").write_text(json.dumps(known, indent=2))
    f = tmp_path / "end-of-year-internationals-2021-2022.json"
    f.write_text(json.dumps([blank], indent=2))
    subprocess.run([sys.executable, str(SCRIPT), "--json-dir", str(tmp_path), "--write"], check=True)
    out = json.loads(f.read_text())[0]
    assert out["home"]["team"] == "" and out["away"]["team"] == ""
