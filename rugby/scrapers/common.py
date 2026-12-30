"""Bits shared by the scrapers for competitions ESPN doesn't cover."""

import json
import re
import time
import unicodedata
from pathlib import Path
from typing import Dict, List, Optional

import requests

# A generic name: these are ordinary public pages, fetched slowly.
HEADERS = {'User-Agent': 'rugby-data/1.0 (open data project)'}
REQUEST_PAUSE = 0.5   # seconds between requests
LINEUP_SIZE = 23
# first names one source shortens where the other doesn't, beyond a shared prefix
NICKNAMES = [{'tom', 'thomas'}, {'will', 'william', 'bill'}, {'ben', 'benjamin'}, {'mike', 'michael'}]


def get_page(url: str) -> Optional[str]:
    """The page's HTML, or None if it couldn't be had after three tries."""
    for attempt in range(3):
        try:
            r = requests.get(url, headers=HEADERS, timeout=30)
        except requests.RequestException:
            time.sleep(3)
            continue
        time.sleep(REQUEST_PAUSE)
        if r.status_code == 200:
            r.encoding = 'utf-8'
            return r.text
        if r.status_code == 429 or r.status_code >= 500:
            time.sleep(10 * (attempt + 1))
            continue
        return None
    return None


def _plain(text: str) -> str:
    return ''.join(c for c in unicodedata.normalize('NFKD', text) if not unicodedata.combining(c))


def name_key(name: str) -> str:
    return re.sub(r'[^a-z]', '', _plain(name or '').lower())


def _tokens(name: str) -> List[str]:
    return [t for t in (name_key(w) for w in (name or '').replace('-', ' ').split()) if t]


def _same_person(a: List[str], b: List[str]) -> bool:
    """Two spellings of one name: extra middle names or surnames, or a
    shortened first name with the same surname."""
    if len(a) < 2 or len(b) < 2:
        return False
    short, long = sorted((a, b), key=len)
    if set(short) <= set(long) and (short[0] == long[0]):
        return True
    if a[1:] != b[1:]:
        return False
    x, y = sorted((a[0], b[0]), key=len)
    return (len(x) >= 3 and y.startswith(x[:3])) or any({x, y} <= n for n in NICKNAMES)


def _title(word: str) -> str:
    """"O'CONNOR" -> "O'Connor", "SMITH-JONES" -> "Smith-Jones", "McFLY" -> "McFly"."""
    word = re.sub(r"[^\W\d_]+", lambda m: m.group(0).capitalize(), word.lower())
    return re.sub(r'\bMc([a-z])', lambda m: 'Mc' + m.group(1).upper(), word)


class NameBook:
    """One spelling per player: the one the competition's files already use,
    else the source's, without accents and with capitals only where expected
    (which is how the original feed spelt them)."""

    def __init__(self, json_dir: Path, prefix: str):
        self.known: Dict[str, str] = {}
        for path in sorted(Path(json_dir).glob(f'{prefix}-*.json')):   # later seasons win
            try:
                matches = json.loads(path.read_text())
            except (OSError, json.JSONDecodeError):
                continue
            if not isinstance(matches, list):
                continue
            for match in matches:
                for side in ('home', 'away'):
                    for player in ((match.get(side) or {}).get('lineup') or {}).values():
                        if player.get('name'):
                            self.known[name_key(player['name'])] = player['name']

    def __call__(self, name: str) -> str:
        name = ' '.join((name or '').split())
        if name_key(name) in self.known:
            return self.known[name_key(name)]
        tokens = _tokens(name)
        hits = {known for known in self.known.values() if _same_person(tokens, _tokens(known))}
        if len(hits) == 1:
            return hits.pop()
        words = [_title(w) if len(w) > 1 and w.replace('Mc', 'MC').isupper() and not (i == 0 and len(w) == 2)
                 else w for i, w in enumerate(name.split())]      # "PJ" as a first name is initials
        return _plain(' '.join(words))


def new_player(name: str, number: int) -> dict:
    return {'name': name, 'on': [0] if number <= 15 else [], 'off': [], 'reds': [], 'yellows': []}


def find_player(lineup: Dict[str, dict], name: Optional[str]) -> Optional[dict]:
    key = name_key(name or '')
    hits = [p for p in lineup.values() if key and name_key(p['name']) == key]
    return hits[0] if len(hits) == 1 else None


def unique_lineup(lineup: Dict[str, dict]) -> Dict[str, dict]:
    """The lineup without unnamed placeholders ("Prenom_1286 Nom_1286") or a
    second listing of a name under a later shirt number."""
    kept: Dict[str, dict] = {}
    seen = set()
    for number, player in sorted(lineup.items(), key=lambda item: int(item[0])):
        if not re.match(r'(?i)prenom[_ ]?\d', player['name']) and player['name'] not in seen:
            seen.add(player['name'])
            kept[number] = player
    return kept


def scoring(minute: int, kind: str, player: Optional[str], value: int) -> dict:
    return {'minute': minute, 'type': kind, 'player': player, 'value': value}


def penalty_try(minute: int) -> List[dict]:
    """Stored as the files store it: 5 for the try and 2 for the automatic conversion."""
    return [scoring(minute, 'Penalty Try', None, 5), scoring(minute, 'Conversion', None, 2)]
