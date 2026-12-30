from rugby.scorers import fix_penalty_try, lineup_name, settle_shared

LINEUP = ["Tawera Kerr-Barlow", "Scott Williams", "Lloyd Williams", "Dan Sinkinson", "Alex Wooton", "Dave Horton"]


def test_other_ways_of_writing_a_lineup_name():
    assert lineup_name(LINEUP, "Kerr Barlow") == "Tawera Kerr-Barlow"
    assert lineup_name(LINEUP, "Sc. Williams") == "Scott Williams"
    assert lineup_name(LINEUP, "Daniel Sinkinson") == "Dan Sinkinson"
    assert lineup_name(LINEUP, "Wootton") == "Alex Wooton"


def test_no_name_when_in_doubt():
    assert lineup_name(LINEUP, "Williams") is None          # two of them
    assert lineup_name(LINEUP, "Tom Horton") is None        # another first name
    assert lineup_name(LINEUP, "Agulla") is None


def test_penalty_try_is_not_a_player():
    old = {"type": "try", "player": "Penalty", "value": 5, "minute": 9}
    side = {"score": 7, "scores": [old, {"type": "Conversion", "value": 2, "minute": 10}]}
    assert fix_penalty_try(side, old, "2012-01-01")
    assert (old["type"], old["player"], old["value"]) == ("Penalty Try", None, 5)
    new = {"type": "Try", "player": "Penalty try", "value": 5, "minute": 9}
    assert fix_penalty_try({"score": 7, "scores": [new]}, new, "2019-01-01")
    assert new["value"] == 7


def test_shared_surname_needs_the_other_source_to_be_clear():
    both = ["Joe Simmonds", "Sam Simmonds"]
    ours = [{"minute": 4}, {"minute": 29}]
    one = [{"player": "Sam Simmonds", "minute": 40}, {"player": "Sam Simmonds", "minute": 70}]
    assert settle_shared(both, ours, one) == {0: "Sam Simmonds", 1: "Sam Simmonds"}
    split = [{"player": "Sam Simmonds", "minute": 5}, {"player": "Joe Simmonds", "minute": 30}]
    assert settle_shared(both, ours, split) == {0: "Sam Simmonds", 1: "Joe Simmonds"}
    assert settle_shared(both, ours, [{"player": "Sam Simmonds", "minute": 60}]) == {}
