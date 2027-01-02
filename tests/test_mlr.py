from rugby.scrapers.espn import mlr_name
from rugby.scrapers.mlr import full_names, merge, parse_page

BOX = """{{rugbybox collapsible
|date = Feb 5
|time = 9:00
|home = '''(1 BP) [[Rugby ATL]]'''
|score = 12−12
|away = [[Anthem RC]]
|try1 = [[Try (rugby)|Penalty Try]] 8' <br /> [[Jason Damm|Damm]] 40
|con1 = Automatic conversion 8'
|try2 = Smith (2) 5', 80+1'
|con2 = [[Carl Meyer (rugby union)|Meyer]] (1/2) 6'
}}"""


def test_parse_page():
    m, = parse_page(BOX, 2022, '2022 Major League Rugby season')
    assert m['date'] == '2022-02-05T09:00:00'
    assert (m['home']['team'], m['away']['team']) == ('Rugby ATL', 'Anthem Rugby Carolina')
    assert [(e['type'], e['player'], e['value']) for e in m['home']['scores']] == [
        ('Penalty Try', None, 7), ('Try', 'Jason Damm', 5)]
    assert sum(e['value'] for e in m['away']['scores']) == 12
    assert m['away']['scores'][1]['player'] == 'Carl Meyer'


def test_scorers_that_dont_add_up_are_left_out():
    m, = parse_page(BOX.replace('12−12', '19−12'), 2022, 'x')
    assert m['home']['scores'] == [] and m['away']['scores']


def test_merge_completes_and_does_not_duplicate():
    new, = parse_page(BOX, 2022, 'x')
    held = [{'date': '2022-02-06T01:00:00', 'home': {'team': 'Rugby ATL', 'score': 12, 'scores': [], 'lineup': {}},
             'away': {'team': 'Anthem Rugby Carolina', 'score': 12, 'scores': [], 'lineup': {}}}]
    assert merge(held, [new]) == {'added': 0, 'scorers': 1} and len(held) == 1
    held[0]['home']['score'] = 99       # a disagreement is not a second match
    assert merge(held, parse_page(BOX, 2022, 'x'), strict=True)['added'] == 0


def test_surnames_take_the_club_full_name():
    def match(player):
        return {'home': {'team': 'A', 'scores': [{'player': player}], 'lineup': {}},
                'away': {'team': 'B', 'scores': [], 'lineup': {}}}
    seasons = {2025: [match('John Smith')], 2026: [match('Smith')]}
    assert full_names(seasons) == 1
    assert seasons[2026][0]['home']['scores'][0]['player'] == 'John Smith'


def test_espn_names_follow_the_date():
    assert mlr_name('RFCLA', '2022-02-05') == 'Rugby ATL'
    assert mlr_name('RFCLA', '2025-02-15') == 'RFC Los Angeles'
    assert mlr_name('California Legion', '2025-03-01') == 'San Diego Legion'
    assert mlr_name('California Legion', '2027-03-27') == 'California Legion'
