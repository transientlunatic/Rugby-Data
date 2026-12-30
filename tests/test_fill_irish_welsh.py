import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))

from fill_irish_welsh_from_wikipedia import lineup, season_of, team  # noqa: E402

FIFTEEN = "'''Ulster''':<br />" + ', '.join(f'{n}. [[Player {chr(64 + n)}xx]] (Malone)' for n in range(1, 16))


def test_teams():
    assert team('Ulster') == 'Ulster Rugby'
    assert team('Llanelli RFC') == 'Llanelli'
    assert team('Glasgow Caledonians') == 'Glasgow Warriors'


def test_season_of():
    assert season_of('1946-10-30') == 1946
    assert season_of('2002-04-19') == 2001


def test_lineup_with_replacements():
    side = lineup(FIFTEEN + ".<br />Replacements: A Smith (for Player Axx 45'), B Jones.")
    assert side['1'] == {'name': 'Player Axx', 'on': [0], 'off': [45], 'reds': [], 'yellows': [], 'position': 'LP'}
    assert side['16']['name'] == 'A Smith' and side['16']['on'] == [45]
    assert side['17']['name'] == 'B Jones' and side['17']['on'] == [] and side['17']['on_unknown']


def test_incomplete_and_empty_lineups():
    assert lineup('1. A Smith, 2. B Jones') == {}
    assert lineup('|lineup2') == {}
