import pytest
from rugby.scrapers.six_nations import clean_team_name
from rugby.scrapers.wikipedia_tests import NOT_A_TEST, rugbyboxes, wiki_matches

BOX = """{{rugbybox
|date = 6 February 2016
|time = 15:25 [[Central European Time|CET]] ([[UTC+1]])
|home = {{ru-rt|FRA|1974}}
|score = 23–21
|away = {{ru|ITA}}
|try1 = [[Virimi Vakatawa|Vakatawa]] 13' m
|stadium = [[Stade de France]], [[Paris]]
}}
{| style="width:100%"
|-
|style="vertical-align:top; width:50%"|
{| cellspacing="0" cellpadding="0"
|-
!width="25"| !!width="25"|
|-
|FB ||'''15'''||[[Maxime Médard]] || || {{suboff|77}}
|-
|RW ||'''14'''||[[Hugo Bonneval]]
|}
|style="vertical-align:top;width:50%"|
{| cellspacing="0" cellpadding="0"
|-
!width="25"| !!width="25"|
|-
|FB ||'''15'''||[[Edoardo Padovani]]
|-
|RW ||'''14'''||[[Leonardo Sarto]]
|}
|}
"""


def test_team_code_with_year_argument():
    assert clean_team_name('{{ru-rt|FRA|1974}}') == 'France'
    assert clean_team_name('{{ru|ZAF}}') == 'South Africa'


def test_box_with_lineup_is_read():
    assert len(list(rugbyboxes(BOX))) == 1
    (m,) = wiki_matches(BOX)
    assert (m['home']['team'], m['home']['score'], m['away']['team'], m['away']['score']) == ('France', 23, 'Italy', 21)
    assert m['home']['lineup']['15']['name'] == 'Maxime Médard'
    assert m['away']['lineup']['14']['name'] == 'Leonardo Sarto'


def test_window_filters_dates():
    assert wiki_matches(BOX, since='2016-03-01') == []


def test_club_and_invitation_sides_are_not_tests():
    assert NOT_A_TEST.search('Barbarians') and NOT_A_TEST.search('South American XV')
    assert not NOT_A_TEST.search('British & Irish Lions') and not NOT_A_TEST.search('Scotland')


def test_prose_lineups_from_tour_pages_go_to_the_right_side():
    from rugby.scrapers.wikipedia_tests import inline_lineups
    players = ', '.join(f'{n}. [[Player {n} (rugby union)|Player {n}]]' for n in range(15, 0, -1))
    text = ("<small>\'\'\'[[New Zealand national rugby union team|New Zealand]]\'\'\': " + players
            + " (capt.),  – \'\'replacements:\'\' 16.[[Sub One]]</small><br/>\n"
            "<small>\'\'\'Italy:\'\'\' " + players + "</small>\n"
            "<small>\'\'\'Short:\'\'\' 15. [[Only One]]</small>")
    (nz, first), (italy, second) = inline_lineups(text)
    assert (nz, italy) == ('New Zealand', 'Italy')
    assert first['15'] == {'name': 'Player 15', 'on': [0], 'off': [], 'reds': [], 'yellows': [], 'position': 'FB'}
    assert first['16']['name'] == 'Sub One' and first['16']['on'] == [] and len(second) == 15


def test_two_team_table_keeps_sides_and_substitution_minutes():
    from rugby.scrapers.wikipedia_tests import side_by_side_lineups
    rows = ''.join(f"|-\n|align=right|[[Home {n}]]||align=right|FB||align=center|{n}||FB||[[Away {n}]] {{{{suboff|70}}}}\n"
                   for n in range(1, 16))
    rows += "|-\n|align=right|{{subon|53}} [[Home Sub]]||align=right|C||align=center|22||C||[[Away Sub]]\n"
    home, away = side_by_side_lineups(rows)
    assert home['15']['name'] == 'Home 15' and away['15']['off'] == [70] and home['22']['on'] == [53]
    assert side_by_side_lineups(rows.split('|-')[1]) == ({}, {})


def test_one_line_box_with_bonus_note_and_yearless_date():
    from rugby.scrapers.wikipedia_tests import wiki_matches
    box = ('{{rugbybox|date=4 June|home=(1 BP) {{ru-rt|ARG}}|score=39–25|away={{ru|NAM}}'
           '|stadium=[[Estadio Charrúa|Charrúa]]}}')
    (m,) = wiki_matches(box, year=2019)
    assert (m['date'][:10], m['home']['team'], m['home']['score'], m['away']['team']) == ('2019-06-04', 'Argentina', 39, 'Namibia')


def test_club_pages_keep_rugby_in_team_names():
    from rugby.scrapers.wikipedia_tests import wiki_matches
    box = '{{rugbybox\n|date=29 September 2006\n|team1=[[Ospreys]]\n|score=49–19\n|team2=Gloucester Rugby\n}}'
    assert wiki_matches(box) == [] and len(wiki_matches(box, clubs=True)) == 1


def test_second_teams_are_named_apart_from_the_test_side():
    from rugby.scrapers.wikipedia_tests import tidy_box
    assert 'Argentina XV' in tidy_box('{{rugbybox|home={{RuA|ARG|name=Argentina XV}}}}')
    assert 'Italy A' in tidy_box('{{rugbybox|away={{ruA-rt|ITA}}}}')


@pytest.mark.parametrize('date', ['19/07/2002', '15:00 2002-07-19', '19 Jul 2002'])
def test_club_page_date_formats(date):
    box = "{{Rugbybox\n| date = %s\n| home = '''[[Border Bulldogs]]'''\n| score = 12 - 25\n| away = [[Falcons]]\n}}" % date
    match, = wiki_matches(box, clubs=True)
    assert match['date'].startswith('2002-07-19')
    assert match['home']['team'] == 'Border Bulldogs'


@pytest.mark.parametrize("raw, name", [
    ("{{Ru-rt|JPN|name=Japan XV}}", "Japan XV"),
    ("{{Ru-rt|New Zealand Māori|name=Māori All Blacks}}", "Māori All Blacks"),
    ("{{ru|New Zealand Māori}}", "New Zealand Māori"),
    ("[[File:British and Irish Lions flag.svg|23px]] [[British & Irish Lions]]", "British & Irish Lions"),
    ("[[British & Irish Lions]] [[File:British and Irish Lions flag.svg|23px]]", "British & Irish Lions"),
    ("[[File:British and Irish Lions flag.svg|23px]]{{flag|British & Irish Lions}}", "British & Irish Lions"),
])
def test_clean_team_name_keeps_names_that_were_lost(raw, name):
    assert clean_team_name(raw) == name


def test_kickers_split_by_br_penalty_tries_and_unmarked_tries():
    box = """{{rugbybox |
date = 7 June 2008|
home = {{ru-rt|ARG}} |
score = 17-9 |
away = {{ru|SCO}} |
try1 = [[Penalty try]] 10'<br />[[A Player|Player]] 49 'm |
pen2 = [[One Kicker|One]] (1/1) 5'<br />[[Two Kicker|Two]] (2/2) 20', 30' |
}}"""
    m = wiki_matches(box)[0]
    assert [e['type'] for e in m['home']['scores']] == ['Penalty Try', 'Try', 'Missed conversion']
    assert [e['player'] for e in m['away']['scores']] == ['One', 'Two', 'Two']
    unmarked = box.replace("49 'm", "49'").replace('pen2', "con1 = [[K Kicker|Kicker]] 50' |\npen2")
    home = wiki_matches(unmarked)[0]['home']['scores']
    assert [(e['type'], e['player']) for e in home][-1] == ('Conversion', 'Kicker')


def test_captain_mark_is_not_the_name():
    from rugby.scrapers.six_nations import lineup_player_name
    assert lineup_player_name('[[Arthur Bergo]] ([[Captain (sports)|c]])') == 'Arthur Bergo'
    assert lineup_player_name('Arthur Bergo ([[Captain (sports)|c]])') == 'Arthur Bergo'
    assert lineup_player_name(' [[Martín Sigren|M. Sigren]] (c)') == 'M. Sigren'
    assert lineup_player_name('([[Captain (sports)|c]])') == ''


def test_replacement_is_never_on_from_kickoff():
    from rugby.scrapers.six_nations import cell_events, transform_lineup_to_standard
    out = transform_lineup_to_standard([
        {'number': 9, 'player': 'Starter', 'events': []},
        {'number': 21, 'player': 'Unused', 'events': []},
        {'number': 22, 'player': 'Late', 'events': cell_events('{{Sub on|40+2}}')},
        {'number': 23, 'player': 'Untimed', 'events': cell_events('{{subon|}}')},
    ])
    assert [out[n]['on'] for n in ('9', '21', '22', '23')] == [[0], [], [42], []]
    assert out['23']['on_unknown'] and 'on_unknown' not in out['21']
