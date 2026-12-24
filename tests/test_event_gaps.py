import json

from rugby.event_gaps import directory_gaps, fix_penalty_try_conversions, match_gap


def side(score, events=()):
    return {'team': 'X', 'score': score, 'scores': [{'type': t, 'value': v} for t, v in events]}


def test_complete_match_has_no_gap():
    m = {'date': '2026-01-01', 'home': side(7, [('Try', 5), ('Conversion', 2)]), 'away': side(3, [('Penalty', 3)])}
    assert match_gap(m) is None


def test_no_events_and_partial():
    none = {'date': '2026-01-01', 'home': side(35), 'away': side(14)}
    partial = {'date': '2026-01-01', 'home': side(7, [('Try', 5)]), 'away': side(0)}
    assert match_gap(none)['kind'] == 'none'
    assert match_gap(partial)['kind'] == 'partial' and match_gap(partial)['events'] == (5, 0)


def test_unplayed_void_and_awarded_are_skipped():
    assert match_gap({'home': side(None), 'away': side(None)}) is None
    assert match_gap({'home': side(28), 'away': side(0), 'status': 'awarded'}) is None
    assert match_gap({'home': side(0), 'away': side(0)}) is None


def test_directory_summary(tmp_path):
    ok = {'date': '2026-01-01', 'home': side(3, [('Penalty', 3)]), 'away': side(0)}
    bad = {'date': '2026-01-08', 'home': side(10), 'away': side(0)}
    (tmp_path / 'celtic-2026-2027.json').write_text(json.dumps([ok, bad]))
    (tmp_path / 'notes.json').write_text('{}')
    rows = list(directory_gaps(tmp_path))
    assert [r['record'] for r in rows] == ['gap', 'summary']
    assert rows[1]['played'] == 2 and rows[1]['gaps'] == 1


def test_penalty_try_without_conversion_is_its_own_kind():
    m = {'date': '2026-01-01', 'home': side(7, [('Penalty Try', 5)]), 'away': side(0)}
    assert match_gap(m)['kind'] == 'penalty_try'
    m['home'] = side(7, [('Penalty Try', 5), ('Conversion', 2)])
    assert match_gap(m) is None
    m['home'] = side(12, [('Penalty Try', 5)])
    assert match_gap(m)['kind'] == 'partial'


def test_fix_penalty_try_conversions():
    ms = [{'date': '2026-01-01', 'home': side(7, [('Penalty Try', 5)]), 'away': side(0)},
          {'date': '2026-01-08', 'home': side(10), 'away': side(0)}]
    assert fix_penalty_try_conversions(ms) == 1
    assert match_gap(ms[0]) is None and ms[0]['events_fix'] == 'penalty_try_conversion'
    assert match_gap(ms[1])['kind'] == 'none'
