"""Fill scoring events for matches that have none (or too few) from a season's Wikipedia page.

    python scripts/fill_events_from_wikipedia.py celtic 2026-2027 "2026–27 United Rugby Championship" --dry-run

Only matches ``rugby data event-gaps`` reports (kind none or partial) are touched, and only
when the Wikipedia match box (same two teams, same score) yields events that add up to the
final score on both sides. Otherwise the match is left alone and reported. A penalty try is
written as ``Penalty Try`` (5) plus an automatic ``Conversion`` (2, no player), as elsewhere
in the data. Player names are completed from the match's lineup where the surname is
unambiguous. Filled matches are tagged ``"events_source": "wikipedia"``.
"""

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'scripts'))

from fill_from_wikipedia import fetch_wikitext  # noqa: E402
from rugby.espn_sync import load_matches, save_matches  # noqa: E402
from rugby.event_gaps import match_gap  # noqa: E402
from rugby.scrapers.espn import same_team  # noqa: E402

BOX = re.compile(r'\{\{rugbybox.*?\n\}\}', re.S)
MIN = re.compile(r"(\d+)(?:\+(\d+))?'")


def strip_links(s: str) -> str:
    s = re.sub(r'\[\[(?:[^\]|]*\|)?([^\]]*)\]\]', r'\1', s)
    s = re.sub(r'\{\{[^}]*\}\}', '', s)
    return re.sub(r'\s+', ' ', s).strip()


def field(box: str, name: str) -> str:
    m = re.search(r'^\|\s*' + name + r'\s*=(.*?)(?=^\|\s*\w+\s*=|\Z|^\}\})', box, re.S | re.M)
    return m.group(1).strip() if m else ''


def minutes(s: str):
    return [int(a) + (int(b) if b else 0) * 0 for a, b in MIN.findall(s)]


def parse_scorers(text: str):
    """[(name or None, minute or None)] from 'Name (2) 31' c, 78'<br />Other 38' c'."""
    out = []
    for part in re.split(r'<br\s*/?>', text):
        part = strip_links(part)
        if not part:
            continue
        ms = minutes(part)
        part = re.sub(r'\(\d+(?:/\d+)?\)', '', part)          # (2) tries, (4/4) kicks
        name = re.split(r"\s*,?\s*\d+(?:\+\d+)?'", part)[0].strip(' ,') or None
        if name and name.lower().startswith('penalty try'):
            name = 'penalty try'
        out += [(name, m) for m in ms] if ms else [(name, None)]
    return out


def complete_name(name: str, lineup: dict) -> str:
    if not name or not lineup:
        return name
    names = [p['name'] for p in lineup.values() if isinstance(p, dict) and p.get('name')]
    initial, _, surname = name.rpartition(' ')
    hits = [n for n in names if n.split(' ')[-1].lower() == (surname or name).lower()
            or n.lower().endswith(' ' + (surname or name).lower())]
    if initial:
        hits = [n for n in hits if n.lower().startswith(initial[0].lower())] or hits
    return hits[0] if len(hits) == 1 else name


def side_events(box: str, i: int, lineup: dict):
    ev = []
    for name, minute in parse_scorers(field(box, f'try{i}')):
        if name == 'penalty try':
            ev += [dict(minute=minute, type='Penalty Try', player=None, value=5),
                   dict(minute=minute, type='Conversion', player=None, value=2)]
        else:
            ev.append(dict(minute=minute, type='Try', player=complete_name(name, lineup), value=5))
    for key, typ, val in ((f'con{i}', 'Conversion', 2), (f'pen{i}', 'Penalty', 3), (f'drop{i}', 'Drop goal', 3)):
        for name, minute in parse_scorers(field(box, key)):
            ev.append(dict(minute=minute, type=typ, player=complete_name(name, lineup), value=val))
    ev.sort(key=lambda e: (e['minute'] if e['minute'] is not None else 999))
    return ev


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('league'); ap.add_argument('season'); ap.add_argument('title')
    ap.add_argument('--wikitext', help='read a saved copy of the page instead of fetching')
    ap.add_argument('--dry-run', action='store_true')
    a = ap.parse_args()
    path = ROOT / 'json' / f'{a.league}-{a.season}.json'
    matches = load_matches(path)
    text = Path(a.wikitext).read_text() if a.wikitext else fetch_wikitext(a.title)
    boxes = []
    for b in BOX.findall(text):
        sc = re.search(r'(\d+)\s*[–-]\s*(\d+)', strip_links(field(b, 'score')))
        if sc:
            boxes.append((strip_links(field(b, 'home')), strip_links(field(b, 'away')), int(sc[1]), int(sc[2]), b))
    filled = skipped = 0
    for m in matches:
        g = match_gap(m)
        if not g or g['kind'] not in ('none', 'partial'):
            continue
        h, aw = m['home']['team'], m['away']['team']
        cand = [b for b in boxes if same_team(h, re.sub(r'\(\d+ BP\)', '', b[0]).strip()) and same_team(aw, re.sub(r'\(\d+ BP\)', '', b[1]).strip())
                and (b[2], b[3]) == (m['home']['score'], m['away']['score'])]
        label = f"{g['date']} {h} {m['home']['score']}-{m['away']['score']} {aw}"
        if len(cand) != 1:
            print(f"SKIP {label}: {len(cand)} matching Wikipedia boxes"); skipped += 1; continue
        box = cand[0][4]
        ev = {s: side_events(box, i, m[s].get('lineup') or {}) for s, i in (('home', 1), ('away', 2))}
        tot = {s: sum(e['value'] for e in ev[s]) for s in ev}
        if (tot['home'], tot['away']) != (m['home']['score'], m['away']['score']):
            print(f"SKIP {label}: events add to {tot['home']}-{tot['away']}"); skipped += 1; continue
        print(f"FILL {label}: " + ', '.join(f"{s} {len(ev[s])} events" for s in ev))
        if not a.dry_run:
            for s in ev:
                m[s]['scores'] = ev[s]
            m['events_source'] = 'wikipedia'
        filled += 1
    print(f"{filled} filled, {skipped} skipped")
    if filled and not a.dry_run:
        save_matches(path, matches)


if __name__ == '__main__':
    main()
