import json

from rugby.player_names import SPELLINGS, apply_spellings, apply_table, load_table, propose, propose_spellings


def match(date, players, scorers=()):
    lineup = {str(j): {"name": n} for j, n in players.items()}
    return {"date": date, "home": {"team": "Exeter", "lineup": lineup,
                                   "scores": [{"type": "try", "player": p} for p in scorers]},
            "away": {"team": "Bath", "lineup": {}, "scores": []}}


def write(tmp_path, *matches):
    (tmp_path / "a-2017-2018.json").write_text(json.dumps(list(matches), indent=2))
    return tmp_path


def test_initial_and_surname_are_joined_with_their_scores(tmp_path):
    d = write(tmp_path,
              match("2017-09-01", {8: "S Simmonds", 12: "Whitten"}, ["S Simmonds", "Whitten"]),
              match("2018-09-01", {8: "Sam Simmonds", 12: "Ian Whitten", 10: "Joe Simmonds"}))
    joins, unresolved = propose(d)
    assert {(j["name"], j["full"]) for j in joins} == {("S Simmonds", "Sam Simmonds"), ("Whitten", "Ian Whitten")}
    assert unresolved == []
    assert apply_table(d, joins) == {"a-2017-2018.json": 2}
    home = json.loads((d / "a-2017-2018.json").read_text())[0]["home"]
    assert home["lineup"]["8"]["name"] == "Sam Simmonds"
    assert [e["player"] for e in home["scores"]] == ["Sam Simmonds", "Ian Whitten"]
    assert apply_table(d, joins) == {}


def test_doubtful_cases_are_left_alone(tmp_path):
    d = write(tmp_path,
              match("2017-09-01", {8: "S Simmonds", 1: "White", 13: "Daly", 2: "Down"}),
              match("2017-09-08", {13: "Daly", 14: "Barry Daly"}),           # both in one squad
              match("2018-09-01", {8: "Sam Simmonds", 7: "Seb Simmonds",     # two candidates
                                   10: "Nic White"}),                        # a prop is not a fly-half
              match("2024-09-01", {2: "James Down"}))                        # years apart
    joins, unresolved = propose(d)
    assert joins == []
    assert {u["name"]: u["reason"] for u in unresolved} == {
        "S Simmonds": "several full names", "White": "different positions",
        "Daly": "both in one squad", "Down": "no full name at this team"}


def test_spellings_differing_by_accent_are_one_player(tmp_path):
    d = write(tmp_path,
              match("2017-09-01", {3: "M Scelzo"}),
              match("2017-09-08", {3: "Martín Scelzo"}), match("2017-09-15", {3: "Martín Scelzo"}),
              match("2017-09-22", {3: "Martin Scelzo"}))
    joins, _ = propose(d)
    assert [j["full"] for j in joins] == ["Martín Scelzo"]


def test_shipped_table_loads():
    assert all({"team", "name", "full", "first_season", "last_season"} <= set(r) for r in load_table())


def sides(date, home, home_name, away="Bath", away_name=None, scorers=()):
    def side(team, name):
        return {"team": team, "lineup": {"10": {"name": name}} if name else {},
                "scores": [{"type": "try", "player": p} for p in scorers] if team == home else []}
    return {"date": date, "home": side(home, home_name), "away": side(away, away_name)}


def test_accent_and_capital_variants_are_joined(tmp_path):
    d = write(tmp_path,
              sides("2017-09-01", "Stade", "Gael Fickou", scorers=["Gaël Fickou"]),
              sides("2017-09-08", "Stade", "Gaël Fickou"),
              sides("2017-11-01", "France", "Gaël Fickou"),
              sides("2023-11-01", "Kobe", "GAËL FICKOU"))           # capitals alone need no shared team
    joins, unresolved = propose_spellings(d)
    assert {(j["name"], j["full"]) for j in joins} == {("Gael Fickou", "Gaël Fickou"), ("GAËL FICKOU", "Gaël Fickou")}
    assert unresolved == []
    apply_spellings(d, joins)
    first = json.loads((d / "a-2017-2018.json").read_text())[0]["home"]
    assert first["lineup"]["10"]["name"] == first["scores"][0]["player"] == "Gaël Fickou"
    assert apply_spellings(d, joins) == {}


def test_possible_namesakes_keep_their_spellings(tmp_path):
    d = write(tmp_path,
              sides("2017-09-01", "Bath", "Jose Lima", "Exeter", "José Lima"),     # both in one match
              sides("2017-09-01", "Sale", "Juan Gomez"), sides("2017-09-01", "Wasps", "Juan Gómez"),  # same day
              sides("2017-09-01", "Leeds", "Andre Joubert"), sides("2023-09-08", "Ealing", "André Joubert"))
    joins, unresolved = propose_spellings(d)
    assert joins == [] and len(unresolved) == 3


def test_shipped_spellings_load():
    assert all({"name", "full", "teams"} <= set(r) for r in load_table(SPELLINGS))


def test_hyphens_and_apostrophes_across_club_and_country(tmp_path):
    d = write(tmp_path,
              sides("2017-09-01", "Ospreys", "Alun-Wyn Jones"),
              sides("2017-11-01", "Wales", "Alun Wyn Jones"), sides("2018-11-01", "Wales", "Alun Wyn Jones"),
              sides("2017-09-09", "Ospreys", "Piula Faasalele"), sides("2017-09-16", "Ospreys", "Piula Fa'asalele"))
    joins, _ = propose_spellings(d)
    assert {(j["name"], j["full"]) for j in joins} == {("Alun-Wyn Jones", "Alun Wyn Jones"),
                                                       ("Piula Faasalele", "Piula Fa'asalele")}


def test_an_uncapitalised_slip_is_never_preferred(tmp_path):
    d = write(tmp_path, sides("2017-09-01", "Canon", "Shota matsuoka"), sides("2017-09-08", "Canon", "Shota matsuoka"),
              sides("2017-09-15", "Canon", "Shota Matsuoka"))
    joins, _ = propose_spellings(d)
    assert [j["full"] for j in joins] == ["Shota Matsuoka"]
