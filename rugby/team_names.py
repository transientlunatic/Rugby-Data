"""Canonical team names.

The sources spell the same club differently by era and competition
("Leinster" / "Leinster Rugby", "Cardiff Blues" / "Cardiff Rugby"). Names are
made canonical here, once, when data is written, so every consumer of the JSON
sees one spelling per club and no downstream alias tables are needed.

``rugby data normalise`` applies this table to existing files (and
``--check`` fails if any file is not canonical, which CI runs as a test).

Sponsor names are never canonical (the plain club name is), so a sponsor
change needs only a new alias line.

Rename entries record *same franchise* changes:
  - Canterbury Crusaders (to 2004) -> Crusaders
  - Neath-Swansea Ospreys (2003-05) -> Ospreys
  - Free State Cheetahs (Currie Cup) and Toyota Cheetahs (Challenge Cup)
    -> Cheetahs
"""

import json
import re
from pathlib import Path
from typing import Dict, Optional, Tuple

TEAM_NAME_ALIASES: Dict[str, str] = {
    'Māori All Blacks': 'New Zealand Māori',
    'British and Irish Lions': 'British & Irish Lions',
    'NZ Māori': 'New Zealand Māori',
    'NZ Maori': 'New Zealand Māori',
    'Crusaders |': 'Crusaders',
    'Cheetahs |': 'Cheetahs',
    'Neath–Swansea Ospreys': 'Ospreys',
    'Glasgow ': 'Glasgow Warriors',
    'Glasgow': 'Glasgow Warriors',
    'Edinburgh': 'Edinburgh Rugby',
    'Leinster': 'Leinster Rugby',
    'Munster': 'Munster Rugby',
    'Ulster': 'Ulster Rugby',
    'Connacht': 'Connacht Rugby',
    'Cardiff': 'Cardiff Rugby',
    'Cardiff Blues': 'Cardiff Rugby',
    'Dragons': 'Dragons RFC',
    'Benetton': 'Benetton Rugby',
    'Zebre': 'Zebre Parma',
    'Sharks': 'Sharks',
    'Hollywoodbets Sharks': 'Sharks',
    'Lions': 'Lions',
    '10bet Lions': 'Lions',
    'Fidelity SecureDrive Lions': 'Lions',
    'Emirates Lions': 'Lions',
    'Stormers': 'Stormers',
    'DHL Stormers': 'Stormers',
    'Blue Bulls': 'Bulls',
    'Bulls': 'Bulls',
    'Vodacom Bulls': 'Bulls',
    'Northampton': 'Northampton Saints',
    'Newcastle Red Bulls': 'Newcastle Falcons',
    'Leicester': 'Leicester Tigers',
    'Bath': 'Bath Rugby',
    'Sale': 'Sale Sharks',
    'Exeter': 'Exeter Chiefs',
    'Newcastle': 'Newcastle Falcons',
    'Worcester': 'Worcester Warriors',
    'Bristol': 'Bristol Bears',
    'Gloucester': 'Gloucester Rugby',
    'Lyon O.U.': 'Lyon',
    'Racing': 'Racing 92',
    'Stade Francais Paris': 'Stade Francais',
    'Clermont Auvergne': 'Clermont',
    'Bordeaux-Beg': 'Bordeaux-Begles',
    'Castres Olympique': 'Castres',
    'Biarritz Olympique': 'Biarritz',
    'Bourgoin-Jallieu': 'Bourgoin',
    # Super Rugby franchises: the short name, not the region-prefixed one. The
    # Cats (1998-2006) are deliberately not folded into the Lions.
    'Auckland Blues': 'Blues',
    'Blues |': 'Blues',
    'Waikato Chiefs': 'Chiefs',
    'Wellington Hurricanes': 'Hurricanes',
    'Otago Highlanders': 'Highlanders',
    'ACT Brumbies': 'Brumbies',
    'Queensland Reds': 'Reds',
    'NSW Waratahs': 'Waratahs',
    'New South Wales Waratahs': 'Waratahs',
    'Western Force': 'Force',
    'Melbourne Rebels': 'Rebels',
    'Coastal Sharks': 'Sharks',
    'Northern Bulls': 'Bulls',
    'Western Stormers': 'Stormers',
    'Golden Cats': 'Cats',
    'Fijian Drua': 'Drua',
    'Sharks (Currie Cup)': 'Sharks',
    'Stormers XXIII': 'Western Province',
    'Canterbury Crusaders': 'Crusaders',
    'Neath-Swansea Ospreys': 'Ospreys',
    'Free State Cheetahs': 'Cheetahs',
    'Toyota Cheetahs': 'Cheetahs',
    # Spanish / Italian Challenge Cup sides (2008-12): sponsor and short forms
    'Dulciora': 'El Salvador',
    'Cetransa El Salvador': 'El Salvador',
    'Oly Mad': 'Olympus Rugby',
    'Crociati Rugby': 'Parma',
    # Older league seasons
    'Bedford': 'Bedford Blues',
    'Rugby': 'Rugby Lions',
    'Bristol Rugby': 'Bristol Bears',
    'AS Béziers': 'Beziers',
    'Béziers': 'Beziers',
    'Biarritz olympique': 'Biarritz',
    'CS Bourgoin-Jallieu': 'Bourgoin',
    'Montferrand': 'Clermont',
    '(BP) Narbonne': 'Narbonne',
    'Stade Français': 'Stade Francais',
    'Stade Français Paris': 'Stade Francais',
    'Stade Toulousain': 'Toulouse',
    'USA Perpignan': 'Perpignan',
    'Aix-en-Provence': 'Provence',
    'Bordeaux-Bègles': 'Bordeaux-Begles',
    'Bordeaux-Bégles': 'Bordeaux-Begles',
    'Mont-de-marsan': 'Mont-de-Marsan',
    'Stade Montois': 'Mont-de-Marsan',
    'Soyaux Angoulême': 'Soyaux Angouleme',
    'Soyaux-Angoulême': 'Soyaux Angouleme',
    'Stade Aurillacois': 'Aurillac',
    'SU Agen': 'Agen',
    'LOU': 'Lyon',
    'Racing Métro': 'Racing 92',
    'Racing Métro 92': 'Racing 92',
    'Racing Métro 92 **': 'Racing 92',
    'Saint-Étienne': 'Saint-Etienne',
    'Valence Romans': 'Valence-Romans',
    'Oyonnax *': 'Oyonnax',
    'Monbautan': 'Montauban',
    'Boland': 'Boland Cavaliers',
    'Border': 'Border Bulldogs',
    'Eastern Province': 'Eastern Province Kings',
    'Mighty Elephants': 'Eastern Province Kings',
    'Transvaal': 'Golden Lions',
    'Gauteng Lions': 'Golden Lions',
    'Natal': 'Sharks',
    'Natal Sharks': 'Sharks',
    'Northern Transvaal': 'Bulls',
    'Free State': 'Cheetahs',
    'Orange Free State': 'Cheetahs',
    'Griqualand West': 'Griquas',
    'South Western Districts': 'SWD Eagles',
    'Mpumalanga Pumas': 'Pumas',
    'South Eastern Transvaal': 'Pumas',
    'Eastern Transvaal': 'Falcons',
    'Gauteng Falcons': 'Falcons',
    'Western Transvaal': 'Leopards',
    'North West': 'Leopards',
    'Platinum Leopards': 'Leopards',
    'Northern Free State': 'Griffons',
    'Western province': 'Western Province',
    'Panasonic Wild Knights': 'Saitama Wild Knights',
    'Sanyo Wild Knights': 'Saitama Wild Knights',
    'Suntory Sungoliath': 'Tokyo Sungoliath',
    'Ricoh Black Rams': 'Black Rams Tokyo',
    'Ricoh Black Rams\n|': 'Black Rams Tokyo',
    'Kobelco Steelers': 'Kobe Steelers',
    'Kobe Kobelco Steelers': 'Kobe Steelers',
    'Yamaha Jubilo': 'Shizuoka BlueRevs',
    'Yamaha Júbilo': 'Shizuoka BlueRevs',
    'Canon Eagles': 'Yokohama Canon Eagles',
    'NEC Green Rockets': 'Green Rockets',
    'Coca-Cola West Red Sparks': 'Coca-Cola Red Sparks',
    'Fukuoka Sanix Blues': 'Munakata Sanix Blues',
    'NTT Com Shining Arcs': 'NTT Shining Arcs',
    'NTT Communications Shining Arcs': 'NTT Shining Arcs',
    'Shining Arcs': 'NTT Shining Arcs',
    'Kubota SpearsTokyo': 'Kubota Spears',
    'Mitsubishi Sagamihara DynaBoars': 'Mitsubishi DynaBoars',
    'Mitsubishi Sagamihara Dynaboars': 'Mitsubishi DynaBoars',
    'Newcastle Gosforth': 'Newcastle Falcons',
    'Brave Lupus Tokyo': 'Toshiba Brave Lupus',
    'Honda Heat': 'Mie Heat',
    'MIE Heat': 'Mie Heat',
    'Green Rockets Tokatsu': 'Green Rockets',
    'Kintetsu Liners': 'Hanazono Liners',
    'Sagamihara DynaBoars': 'Mitsubishi DynaBoars',
    'Toyota Shuttles': 'Shuttles Aichi',
    'Toyota Industries Shuttles': 'Shuttles Aichi',
    'Spears Tokyo Bay': 'Kubota Spears',
    'Yokohama Eagles': 'Yokohama Canon Eagles',
    'BlackRams Tokyo': 'Black Rams Tokyo',
    'HANAZONO KINTETSU LINERS': 'Hanazono Liners',
    'SAITAMA WILD KNIGHTS': 'Saitama Wild Knights',
    'SHIZUOKA BlueRevs': 'Shizuoka BlueRevs',
    'YAMAHA SHIZUOKA BlueRevs': 'Shizuoka BlueRevs',
    'TOKYO SUNGOLIATH': 'Tokyo Sungoliath',
    'TOYOTA VERBLITZ': 'Toyota Verblitz',
    'URAYASU D-Rocks': 'Urayasu D-Rocks',
    'YOKOHAMA CANON EAGLES': 'Yokohama Canon Eagles',
    'TOSHIBA BRAVE LUPUS MUSASHI': 'Toshiba Brave Lupus',
    'TOCHIGI Honda HEAT': 'Mie Heat',
    'KAWAGOE SAYAMA SECOM RUGGUTs': 'Secom Rugguts',
    'GREEN WARRIORS TOKATSU': 'Green Rockets',
    'Mazda Blue Zoomers': 'Hiroshima Skyactivs',
    'TOSHIBA BRAVE LUPUS TOKYO': 'Toshiba Brave Lupus',
    'NIPPON STEEL KAMAISHI SEAWAVES': 'Kamaishi Seawaves',
    'Kurita Water Gush Akishima': 'Kurita Water Gush',
    'SHIMIZU KOTO BLUE SHARKS': 'Shimizu Blue Sharks',
    'Chugoku Electric Power Red Regulions': 'Chugoku Red Regulions',
    'NTTdocomo RedHurricanes Osaka': 'NTT DoCoMo Red Hurricanes',
    'RedHurricanes Osaka': 'NTT DoCoMo Red Hurricanes',
    'SKYACTIVS HIROSHIMA': 'Hiroshima Skyactivs',
    'MIE Honda HEAT': 'Mie Heat',
    'SAYAMA SECOM RUGGUTs': 'Secom Rugguts',
    'HINO RED DOLPHINS': 'Hino Red Dolphins',
    'KOBELCO KOBE STEELERS': 'Kobe Steelers',
    'Kyushudenryoku KyudenVoltex': 'Kyuden Voltex',
    'ShiningArcs TOKYO-BAY URAYASU': 'NTT Shining Arcs',
    'Yakult Levins Toda': 'Yakult Levins',
    'GREEN ROCKETS TOKATSU': 'Green Rockets',
    # Qualifier country codes and older second-tier / MLR club names
    'ALG': 'Algeria',
    'AND': 'Andorra',
    'AUT': 'Austria',
    'BAH': 'Bahamas',
    'BAR': 'Barbados',
    'BDI': 'Burundi',
    'BER': 'Bermuda',
    'BGR': 'Bulgaria',
    'BUL': 'Bulgaria',
    'BIH': 'Bosnia and Herzegovina',
    'BOT': 'Botswana',
    'BWA': 'Botswana',
    'BUR': 'Burkina Faso',
    'CAY': 'Cayman Islands',
    'CYM': 'Cayman Islands',
    'CHE': 'Switzerland',
    'CHN': 'China',
    'CMR': 'Cameroon',
    'CRO': 'Croatia',
    'HRV': 'Croatia',
    'CYP': 'Cyprus',
    'DEN': 'Denmark',
    'DNK': 'Denmark',
    'ECU': 'Ecuador',
    'EST': 'Estonia',
    'FIN': 'Finland',
    'GHA': 'Ghana',
    'GUA': 'Guatemala',
    'GUM': 'Guam',
    'GUY': 'Guyana',
    'HUN': 'Hungary',
    'INA': 'Indonesia',
    'IND': 'India',
    'IRN': 'Iran',
    'ISR': 'Israel',
    'JAM': 'Jamaica',
    'KAZ': 'Kazakhstan',
    'LAT': 'Latvia',
    'LCA': 'Saint Lucia',
    'LKA': 'Sri Lanka',
    'SRI': 'Sri Lanka',
    'LTU': 'Lithuania',
    'LUX': 'Luxembourg',
    'MAD': 'Madagascar',
    'MDG': 'Madagascar',
    'MAR': 'Morocco',
    'MAS': 'Malaysia',
    'MYS': 'Malaysia',
    'MLT': 'Malta',
    'MUS': 'Mauritius',
    'NGA': 'Nigeria',
    'NGR': 'Nigeria',
    'NIU': 'Niue',
    'PAK': 'Pakistan',
    'PHI': 'Philippines',
    'PNG': 'Papua New Guinea',
    'SCG': 'Serbia and Montenegro',
    'SER': 'Serbia',
    'SGP': 'Singapore',
    'SIN': 'Singapore',
    'SLO': 'Slovenia',
    'SOL': 'Solomon Islands',
    'SVG': 'Saint Vincent and the Grenadines',
    'SWZ': 'Eswatini',
    'TAH': 'Tahiti',
    'THA': 'Thailand',
    'TPE': 'Chinese Taipei',
    'TWN': 'Chinese Taipei',
    'TRI': 'Trinidad and Tobago',
    'TTO': 'Trinidad and Tobago',
    'UZB': 'Uzbekistan',
    'VAN': 'Vanuatu',
    'VEN': 'Venezuela',
    'ZMB': 'Zambia',
    'Bristol Shoguns': 'Bristol Bears',
    'Doncaster': 'Doncaster Knights',
    'Nottingham Rugby': 'Nottingham',
    'Rotherham': 'Rotherham Titans',
    'Earth Titans': 'Rotherham Titans',
    'Penzance & Newlyn': 'Cornish Pirates',
    'Penzance & Newyln': 'Cornish Pirates',
    'Gosforth': 'Newcastle Falcons',
    'Wakefiel': 'Wakefield',
    'Bedfords Blues': 'Bedford Blues',
    'Henley Hwaks': 'Henley Hawks',
    'Pertemps Bees': 'Birmingham & Solihull',
    'Jersey': 'Jersey Reds',
    'Leeds Tykes': 'Leeds Carnegie',
    'Glendale Raptors': 'Colorado Raptors',
    'Austin Elite': 'Austin Gilgronis',
    'NOLA Gold': 'New Orleans Gold',
    'Rugby United NY': 'Rugby New York',
    'Rugby United New York': 'Rugby New York',
    'RUNY': 'Rugby New York',
    'Houston Sabercats': 'Houston SaberCats',
    'Rugby Football Club Los Angeles': 'RFC Los Angeles',
    'Anthem RC': 'Anthem Rugby Carolina',
    'Queensland': 'Reds',
    'Counties': 'Counties Manukau',
}

# A JSON string value following a "team" key, in compact or indented files.
_TEAM_VALUE = re.compile(r'("team"\s*:\s*)("(?:[^"\\]|\\.)*")')
# "<comp>-YYYY-YYYY.json" with the years the wrong way round.
_SEASON_FILE = re.compile(r"^(?P<comp>.+)-(?P<a>\d{4})-(?P<b>\d{4})(?P<ext>\.json)$")


# Country codes some international pages leave as text
TEAM_NAME_ALIASES.update({
    'DEU': 'Germany', 'FJI': 'Fiji', 'MDA': 'Moldova', 'NLD': 'Netherlands', 'POL': 'Poland',
    'PRT': 'Portugal', 'SPA': 'Spain', 'SUI': 'Switzerland', 'SWE': 'Sweden', 'UKR': 'Ukraine',
    'URY': 'Uruguay',
    'ALB': 'Albania', 'COK': 'Cook Islands', 'COL': 'Colombia', 'GRE': 'Greece', 'JAP': 'Japan',
    'MEX': 'Mexico', 'NOR': 'Norway', 'PER': 'Peru', 'SEN': 'Senegal', 'TUN': 'Tunisia',
    'WSM': 'Samoa', 'ZAM': 'Zambia',
})


def canonical_team_name(name: Optional[str]) -> Optional[str]:
    """Canonical spelling of ``name`` (stripped); ``None`` and blanks pass through."""
    if name is None:
        return None
    return TEAM_NAME_ALIASES.get(name, TEAM_NAME_ALIASES.get(name.strip(), name.strip()))


def normalise_match_teams(match: dict) -> dict:
    """Canonicalise the team names of one match dict in place and return it."""
    for side in ("home", "away"):
        side_data = match.get(side)
        if isinstance(side_data, dict) and "team" in side_data:
            side_data["team"] = canonical_team_name(side_data["team"])
    return match


def rewrite_team_names(text: str) -> Tuple[str, Dict[str, int]]:
    """Canonicalise every ``"team": "..."`` value in JSON ``text``.

    Substitutes in place, leaving every other byte (indentation, key order,
    number formatting, unicode escapes) untouched so the diff shows only the
    names that changed. Returns (new text, {old name: count}). Idempotent.
    """
    changed: Dict[str, int] = {}

    def sub(m: "re.Match") -> str:
        literal = m.group(2)
        old = json.loads(literal)
        new = canonical_team_name(old)
        if new == old:
            return m.group(0)
        changed[old] = changed.get(old, 0) + 1
        escaped = "\\u" in literal   # keep the file's escaping style
        return m.group(1) + json.dumps(new, ensure_ascii=escaped)

    return _TEAM_VALUE.sub(sub, text), changed


def canonical_filename(name: str) -> str:
    """Put the years of a ``comp-YYYY-YYYY.json`` name in ascending order
    (``top14-2011-2010.json`` holds the 2010-2011 season)."""
    m = _SEASON_FILE.match(name)
    if m and int(m.group("b")) < int(m.group("a")):
        return f"{m.group('comp')}-{m.group('b')}-{m.group('a')}{m.group('ext')}"
    return name


def normalise_directory(directory: Path, check: bool = False) -> Dict[str, dict]:
    """Make every ``*.json`` in ``directory`` canonical.

    Returns {filename: {"renamed_to": str | None, "teams": {old: count}}} for
    files that needed changes. With ``check`` nothing is written.
    """
    report: Dict[str, dict] = {}
    for path in sorted(Path(directory).glob("*.json")):
        text = path.read_text()
        new_text, changed = rewrite_team_names(text)
        target = canonical_filename(path.name)
        if not changed and target == path.name:
            continue
        report[path.name] = {"renamed_to": target if target != path.name else None, "teams": changed}
        if check:
            continue
        if target != path.name and (path.parent / target).exists():
            raise FileExistsError(f"cannot rename {path.name}: {target} already exists")
        if changed:
            path.write_text(new_text)
        if target != path.name:
            path.rename(path.parent / target)
    return report
