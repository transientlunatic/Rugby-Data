"""The Pro D2 (LNR) and RFU Championship (Ultimate Rugby) scrapers."""

import html
import json
from datetime import datetime, timezone

from rugby.scrapers import common, lnr, ultimaterugby


def names(tmp_path, known=()):
    path = tmp_path / 'pro-d2-2025-2026.json'
    lineup = {str(i + 1): {'name': n} for i, n in enumerate(known)}
    path.write_text(json.dumps([{'home': {'lineup': lineup}, 'away': {}}]))
    return common.NameBook(tmp_path, 'pro-d2')


class TestNames:
    def test_keeps_the_spelling_already_used(self, tmp_path):
        book = names(tmp_path, ['Farai Mudariki', 'Matty Ward', 'Clement Martinez'])
        assert book('Farai Tapuwa MUDARIKI') == 'Farai Mudariki'
        assert book('Matthew Ward') == 'Matty Ward'
        assert book('Jules MARTINEZ') == 'Jules Martinez'       # a different Martinez

    def test_new_names_lose_capitals_and_accents(self, tmp_path):
        book = names(tmp_path)
        assert book("Andréa O'DONNELL-SACCO") == "Andrea O'Donnell-Sacco"
        assert book('PJ McFLY') == 'PJ McFly'


CALENDAR = '''<div class="calendar-results__inner">
<div class="calendar-results__fixture-date title">jeudi 05 novembre </div>
<div class="calendar-results__line">
 <a class="club-line__name base-link" > SU Agen </a>
 <a href="https://prod2.lnr.fr/feuille-de-match/2026-2027/j10/1-agen-biarritz" class="match-line__score" > 52 - 17 </a>
 <a class="club-line__name base-link" > Biarritz Olympique PB </a>
</div>
<div class="calendar-results__fixture-date title">jeudi 21 janvier </div>
<div class="calendar-results__line">
 <a class="club-line__name base-link" > US Dax </a> <span>21h00</span>
 <a href="https://prod2.lnr.fr/feuille-de-match/2026-2027/j10/2-dax-brive">Feuille de match</a>
 <a class="club-line__name base-link" > CA Brive </a>
</div></div>'''


def test_lnr_calendar():
    played, coming = lnr.parse_calendar(CALENDAR, '2026-2027', {'round': 10}, today='2026-12-28')
    assert (played['home'], played['away'], played['home_score'], played['away_score']) == ('Agen', 'Biarritz', 52, 17)
    assert played['date'] == '2026-11-05' and played['completed'] and played['round'] == 10
    assert coming['kickoff'] == '2027-01-21T20:00:00.000Z' and not coming['completed']


def compositions(first, second, visiting_first):
    blocks = ''.join(f'<span class="player-block__number">{n}</span><p class="player-block__name">{club} P{n}</p>'
                     for club in (first, second) for n in range(1, 24))
    flag = ' line-up__classic--visiting-first' if visiting_first else ''
    return f'<div class="line-up__classic{flag}">{blocks}</div>'


def test_lnr_lineups_say_which_side_is_listed_first(tmp_path):
    book = names(tmp_path)
    for flag, first, second in ((False, 'Home', 'Away'), (True, 'Away', 'Home')):
        got = lnr.parse_lineups(compositions(first, second, flag), book)
        assert got['home']['1']['name'] == 'Home P1' and got['away']['23']['name'] == 'Away P23'
        assert got['home']['1']['on'] == [0] and got['home']['16']['on'] == []


def test_lnr_timeline(tmp_path):
    scorer, kicker = {'firstName': 'Hugo', 'lastName': 'B'}, {'firstName': 'Craig', 'lastName': 'W'}
    point = lambda subtype, minute, **kw: dict(type='Point', subtype=subtype, club='home', period=1,
                                               minute=minute, additionalMinute=0, **kw)
    facts = [point('Essai', 3, player=scorer, conversionPlayer=kicker), point('Essai de pénalité', 9)]
    page = f":game-facts='{html.escape(json.dumps(facts))}'"
    got = lnr.build_detail(lnr.parse_timeline(page), {}, names(tmp_path))
    assert [(e['type'], e['value']) for e in got['home']['scores']] == [
        ('Try', 5), ('Conversion', 2), ('Penalty Try', 5), ('Conversion', 2)]


def test_championship_list_and_summer_time():
    item = lambda n, start, scores='': f'''<div class="match-item">
      <meta itemprop="name" content="Coventry Rugby v Caldy RFC - Champ Rugby 2026/27" />
      <meta itemprop="eventStatus" content="Confirmed" />
      <meta itemprop="url" content="https://www.ultimaterugby.com/match/x/{n}" />
      <meta itemprop="startDate" content="{start}" />{scores}</div>'''
    page = item(1, '2026-09-18T17:45:00+00:00', '<span class="score win">38</span><span class="score">31</span>')
    page += item(2, '2027-01-02T13:00:00+00:00')
    played, coming = ultimaterugby.parse_list(page, datetime(2026, 12, 28, tzinfo=timezone.utc))
    assert (played['home'], played['away'], played['home_score']) == ('Coventry', 'Caldy', 38)
    assert played['kickoff'] == '2026-09-18T18:45:00.000Z'     # an hour early on the site in summer
    assert coming['kickoff'] == '2027-01-02T13:00:00.000Z' and not coming['completed']


def test_championship_commentary(tmp_path):
    entry = lambda side, minute, kind, who: (f'<div class="event event-{side}"><div class="time">{minute}\'</div>'
                                             f'<b>{who}</b><div class="text-muted">{kind}</div></div>')
    page = (entry('home', 60, 'Substitution', 'Ben On<br/> Al Off') + entry('home', 9, 'Kick at Goal', 'Al Off')
            + entry('away', 5, 'Penalty Try', 'Caldy RFC'))
    lineup = {'10': common.new_player('Al Off', 10), '16': common.new_player('Ben On', 16)}
    got = ultimaterugby.build_detail(ultimaterugby.parse_commentary(page), {'home': lineup}, names(tmp_path))
    assert [(e['type'], e['player']) for e in got['home']['scores']] == [('Penalty', 'Al Off')]
    assert sum(e['value'] for e in got['away']['scores']) == 7
    assert got['home']['lineup']['10']['off'] == [60] and got['home']['lineup']['16']['on'] == [60]


def test_championship_rounds():
    games = [('A', 'B', 1), ('C', 'D', 2), ('B', 'A', 3), ('C', 'A', 4)]
    events = [{'home': h, 'away': a, 'kickoff': str(k)} for h, a, k in games]
    ultimaterugby.number_rounds(events)
    assert [e['round'] for e in events] == [1, 1, 2, 3]
