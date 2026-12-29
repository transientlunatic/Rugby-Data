from rugby.scrapers import japan


def test_tidy_name():
    assert japan.tidy_name("ATSUSHI  TANABE") == "Atsushi Tanabe"
    assert japan.tidy_name("QUADE COOPER （C）") == "Quade Cooper"
    assert japan.tidy_name("masahito yamamoto") == "Masahito Yamamoto"
    assert japan.tidy_name("Damian de Allende") == "Damian de Allende"


def test_name_keys():
    assert japan.name_key("Richie Mo'unga") == japan.name_key("Richie Mounga")
    assert japan.romaji_key("Goushi Tachikawa") == japan.romaji_key("Goshi Tachikawa")


def test_reconcile_penalty_try_value():
    events = [{"minute": 3, "type": "Penalty try", "player": "Penalty try"}]
    assert japan.reconcile(events, 7)[0]["value"] == 7
    assert japan.reconcile(events, 5)[0]["value"] == 5
    assert japan.reconcile(events, 10) == []


def _cell(ident):
    return f'<a href="/player/profile/{ident}/">x</a>'


def test_top_league_lineups():
    squad = ('<table><tr><td class="position">FW</td><td class="number">1</td><td id="player-{0}" class="name">'
             '</td></tr><tr><td class="position"></td><td class="number">16</td><td id="player-{1}" class="name">'
             "</td></tr></table>")
    page = (
        '<table><tr><td class="home try">' + _cell(1) + '</td><th><p class="time">6’</p></th>'
        '<td class="away"></td></tr>'
        '<tr><td></td><th><p class="half">前半終了</p></th><td></td></tr>'
        '<tr><td class="home change"><p class="o">' + _cell(1) + '</p><p class="i">' + _cell(2) + "</p></td>"
        '<th><p class="time">10’</p></th><td class="away yellow">' + _cell(3) + "</td></tr></table>"
        '<div class="member"><div class="home">' + squad.format(1, 2) + '</div><div class="away">'
        + squad.format(3, 4) + '</div></div><div class="information"></div>')
    lineups, events = japan.top_league_lineups(page, {"1": "A One", "2": "B Two", "3": "C Three", "4": "D Four"})
    assert lineups[0]["1"] == {"name": "A One", "on": [0], "off": [50], "reds": [], "yellows": []}
    assert lineups[0]["16"]["on"] == [50]
    assert lineups[1]["1"]["yellows"] == [50]
    assert events == [[{"minute": 6, "type": "Try", "player": "A One"}], []]
