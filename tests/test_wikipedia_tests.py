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
