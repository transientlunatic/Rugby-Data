import pandas as pd
from rugby.bonus_rules import get_rules, DEFAULT, TOP14, EURO_2026
from rugby.tournament import Tournament


def test_rule_selection():
    assert get_rules("euro-champions", "2025-2026") == DEFAULT
    assert get_rules("euro-champions", "2026-2027") == EURO_2026
    assert get_rules("euro-challenge", "2026-2027") == EURO_2026
    assert get_rules("Top 14", "2025-2026") == TOP14
    assert get_rules("celtic", "2026-2027") == DEFAULT


def _table(name, season):
    t = Tournament(name, season, [])
    # 5-3 tries (2 more) and 3-0 tries (3 more, <4)
    t.results_table = lambda: pd.DataFrame(
        [["A", "B", 30, 20, 10, 5, 3], ["C", "D", 21, 17, 4, 3, 0]],
        columns=["home", "away", "home_score", "away_score", "difference", "home tries", "away tries"])
    t.teams = lambda: [type("T", (), {"short_name": n})() for n in "ABCD"]
    return {r.team.short_name: r.bonus for r in t.league_table().itertuples()}


def test_euro_bonus_changes():
    old = _table("euro-champions", "2025-2026")
    new = _table("euro-champions", "2026-2027")
    assert old["A"] == 1 and old["C"] == 0
    assert new["A"] == 0 and new["C"] == 1 and new["D"] == 1
