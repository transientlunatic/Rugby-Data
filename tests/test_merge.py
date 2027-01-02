"""A re-scrape must never thin out a season file."""
from rugby.cleanup import mark_void
from rugby.merge import merge_matches
from rugby.scrapers.six_nations import cell_events
from rugby.validation import lost_data


def match(date="2026-02-28T06:05:00Z", home="Chiefs", away="Crusaders", score=(5, 0), lineup=None, scores=None, **extra):
    return {"date": date,
            "home": {"team": home, "score": score[0], "lineup": lineup or {}, "scores": scores or []},
            "away": {"team": away, "score": score[1], "lineup": {}, "scores": []}, **extra}


def player(name, on=(0,), off=()):
    return {"name": name, "on": list(on), "off": list(off), "reds": [], "yellows": []}


def tried(player_name, minute=5):
    return {"minute": minute, "type": "Try", "player": player_name, "value": 5}


def test_keeps_lineups_and_missing_matches():
    held = [match(lineup={"10": player("Damian McKenzie")}, lineup_source="espn"),
            match(date="2026-06-20T07:05:00Z", home="Blues", away="Reds")]
    merged = merge_matches(held, [match()])
    assert merged == held


def test_takes_events_that_add_up_and_keeps_full_names():
    lineup = {"10": player("Damian McKenzie"), "12": player("Quinn Tupaea")}
    held = [match(score=(7, 0), lineup=lineup, scores=[tried("Quinn Tupaea")])]
    conversion = {"minute": 6, "type": "Conversion", "player": "McKenzie", "value": 2}
    merged = merge_matches(held, [match(score=(7, 0), scores=[tried("Tupaea"), conversion])])
    assert [e["player"] for e in merged[0]["home"]["scores"]] == ["Quinn Tupaea", "Damian McKenzie"]
    # and once ours add up they are left alone
    assert merge_matches(merged, [match(score=(7, 0), scores=[tried("Someone Else")])]) == merged


def test_announced_lineup_gives_way_to_the_one_that_played():
    held = [match(score=(None, None), lineup={"10": player("A Announced")})]
    merged = merge_matches(held, [match(lineup={"10": player("B Played", off=[60])})])
    assert merged[0]["home"]["lineup"]["10"]["name"] == "B Played"
    assert merged[0]["home"]["score"] == 5


def test_moved_fixture_and_filled_placeholder_are_not_duplicated():
    held = [match(date="2027-01-29", score=(None, None)),
            match(date="2027-06-19", home="TBC", away="TBC", score=(None, None))]
    new = [match(date="2027-01-28", score=(None, None)),
           match(date="2027-06-19", home="Blues", away="Reds", score=(None, None))]
    assert [(m["date"], m["home"]["team"]) for m in merge_matches(held, new)] == [
        ("2027-01-28", "Chiefs"), ("2027-06-19", "Blues")]


def test_lost_data_is_reported():
    held = [match(lineup={"10": player("Damian McKenzie")}), match(home="Blues", away="Reds")]
    assert [message for _, message in lost_data(held, [match()])] == ["its line-up has gone", "the match has gone"]
    assert lost_data(held, held) == []


def test_old_scoreless_draws_are_results():
    draw = match(date="1952-11-08", score=(0, 0))
    assert mark_void([draw]) == 0 and draw["home"]["score"] == 0


def test_sent_off_card_count_is_not_a_minute():
    assert cell_events("{{sent off|0|43}}") == [{"type": "red_card", "minute": 43}]
    assert cell_events("{{sent off|2|7|37}}") == [{"type": "yellow_card", "minute": 7},
                                                   {"type": "red_card", "minute": 37}]
