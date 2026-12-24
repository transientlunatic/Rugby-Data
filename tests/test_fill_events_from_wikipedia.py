import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location('fill_events', Path(__file__).resolve().parent.parent / 'scripts' / 'fill_events_from_wikipedia.py')
fe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fe)

BOX = """{{rugbybox collapsible2
| date = 5 December
| home = [[Cardiff Rugby|Cardiff]]
| score = 7–10
| away = [[Ulster Rugby|Ulster]]
| try1 = [[Johan Mulder|Mulder]] 36' c
| con1 = [[Jarrod Evans|J Evans]] (1/1) 37'
| pen1 =
| try2 = penalty try, 70'
| con2=
| pen2 = [[Nathan Doak|Doak]] (1) 12'
}}"""


def test_parse_scorers_names_minutes_and_counts():
    assert fe.parse_scorers("[[A|Ludwig]] (2) 31' c, 78'<br />[[B|de Wet]] 38' c") == [('Ludwig', 31), ('Ludwig', 78), ('de Wet', 38)]
    assert fe.parse_scorers("[[x|Bosch]] (4/4) 32', 39'") == [('Bosch', 32), ('Bosch', 39)]


def test_side_events_add_up_with_penalty_try_conversion():
    home = fe.side_events(BOX, 1, {'9': {'name': 'Jarrod Evans'}, '10': {'name': 'Johan Mulder'}})
    away = fe.side_events(BOX, 2, {})
    assert sum(e['value'] for e in home) == 7 and home[1]['player'] == 'Jarrod Evans'
    assert sum(e['value'] for e in away) == 10
    assert [e['type'] for e in away] == ['Penalty', 'Penalty Try', 'Conversion']
