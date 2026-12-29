"""Add line-ups and scorers from match reports saved on disk.

    python scripts/match_reports/saved_pages.py <folder> [--dry-run]

Rules only, no language model. Only facts are written to json/: names, shirt numbers,
substitution minutes, scorers, referee and attendance. No report text is kept, and the
saved pages must stay out of the repository.

A side's line-up is used only if exactly 15 starting places can be read. Scorers are used
only if both sides' events add up to the final score already held.
"""
import collections, datetime, html, itertools, json, re, sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(Path(__file__).parent), str(REPO / 'scripts')]
from apply import accept, events  # noqa: E402
from fill_events_from_wikipedia import load_matches, save_matches  # noqa: E402

ALIASES = {
    'Borders': ['The Borders', 'Borders', 'Border Reivers'], 'Bridgend': ['Bridgend'], 'Caerphilly': ['Caerphilly'],
    'Cardiff Rugby': ['Cardiff'], 'Connacht Rugby': ['Connacht'], 'Ebbw Vale': ['Ebbw Vale', 'Ebbw'],
    'Edinburgh Rugby': ['Edinburgh Rugby', 'Edinburgh'], 'Glasgow Warriors': ['Glasgow Rugby', 'Glasgow'],
    'Leinster Rugby': ['Leinster'], 'Llanelli': ['Llanelli'], 'Munster Rugby': ['Munster'], 'Neath': ['Neath'],
    'Newport': ['Newport'], 'Pontypridd': ['Pontypridd'], 'Swansea': ['Swansea'], 'Ulster Rugby': ['Ulster'],
}
TEAM_OF = {a.lower(): team for team, al in ALIASES.items() for a in al}
TEAM = '|'.join(sorted((a for al in ALIASES.values() for a in al), key=len, reverse=True))
# Shirt numbers in the order the reports list them: full back first, then the forwards.
SHIRTS = [15, 14, 13, 12, 11, 10, 9, 1, 2, 3, 4, 5, 6, 7, 8]
LABEL = re.compile(r'(?i)(?<![A-Za-z])(penalty tries|penalty try(?=\s*:)|tries|try|conversions?|cons?|penalties|'
                   r'penalty|pens?|drop[ -]?goals?|dgs?|t(?=:)|c(?=:)|p(?=:))\s*[:\-–]')
NOTES = re.compile(r'(?i)\(\s*c(?:apt(?:ain)?)?\s*\)|,?\s*\bcapt(?:ain)?\b\.?')
NAME = re.compile(r"(?:[A-Z][A-Za-z]?\.?\s){0,2}(?:(?:van|de|du|di|le|ten)\s)?[A-Z][A-Za-z'’\-]+(?:\s[A-Z][A-Za-z'’\-]+){0,2}$", re.I)


def clean(page):
    """Page text with one line per block element."""
    s = re.sub(r'(?is)<!--.*?-->|<script.*?</script>|<style.*?</style>', '', page)
    s = re.sub(r'\s+', ' ', s)
    s = re.sub(r'(?i)<(?:br|p|hr|/p|/div|div|/?tr|/?table|/?td)\b[^>]*>', '\n', s)
    s = html.unescape(re.sub(r'<[^>]+>', '', s)).replace('\xa0', ' ')
    return '\n'.join(line.strip() for line in s.split('\n') if line.strip())


def tidy(name):
    name = re.sub(r'\b([A-Z])\.\s*', r'\1 ', NOTES.sub('', name))
    return re.sub(r'\s+', ' ', name).strip(' .;:,')


def surname(name):
    return name.split()[-1].lower() if name else ''


def find(name, names):
    """The one entry of names that name could refer to, or None."""
    name = tidy(name)
    hits = [n for n in names if n.lower() == name.lower()]
    if not hits:
        hits = [n for n in names if surname(n) == surname(name)]
        if len(hits) > 1 and len(name.split()) > 1:
            hits = [n for n in hits if n[0].lower() == name[0].lower()]
    return hits[0] if len(hits) == 1 else None


def lineup(starters, bench):
    """Stored line-up from the text after 'Team:' and after 'Replacements:'."""
    subs = []  # (player on, player off, minute)

    def inline(m):
        sub = re.fullmatch(r'\s*(.*?)[\s,]+(\d+)\s*(?:mins?)?\s*', m[1])
        if sub:
            before = re.split(r'[,;:]', m.string[:m.start()])[-1]
            subs.append((tidy(sub[1]), tidy(before), int(sub[2])))
        return ''

    starters = re.sub(r'\(([^()]*)\)', inline, NOTES.sub('', starters))
    names = [tidy(n) for n in re.split(r'[,;:]|(?<=[a-z]{3})\.\s', starters) if tidy(n)]
    if len(names) == 14:  # a comma missing between two names
        names = [n for name in names for n in re.split(r'(?<=[a-z]{2}) (?=(?:[A-Z] ){1,2}[A-Z][a-z])', name)]
    if len(names) != 15:
        return None
    out, known = {}, []
    for shirt, name in zip(SHIRTS, names):
        if NAME.match(name) and ' or ' not in name:
            out[str(shirt)] = {'name': name, 'on': [0], 'off': [], 'reds': [], 'yellows': []}
            known.append(name)

    spare = []
    bench = re.sub(r'\bmins?\b', '', NOTES.sub('', bench or ''))
    for part in re.split(r'[,;]|\.\s+(?=[A-Z][a-z])', bench):
        m = re.fullmatch(r'\s*(.*?)\s+for\s+(.*?)\s*\(?\s*(\d+)?\s*\)?\.?\s*', part)
        name = tidy(m[1] if m else re.sub(r'\(.*?\)', '', part))
        if not name or not NAME.match(name) or ' or ' in name or name.lower() == 'a n other':
            continue
        name = name[0].upper() + name[1:]
        if name.lower() not in (n.lower() for n in spare):
            spare.append(name)
        if m and m[3]:
            subs.append((name, tidy(m[2]), int(m[3])))
    for on, _, _ in subs:
        if not find(on, spare + known):
            spare.append(on)
    for i, name in enumerate(n for n in spare if n not in known):
        out[str(16 + i)] = {'name': name, 'on': [], 'off': [], 'reds': [], 'yellows': []}
    entries = {e['name']: e for e in out.values()}
    for on, off, minute in sorted(subs, key=lambda s: s[2]):
        on, off = find(on, list(entries)), find(off, list(entries))
        if on and off and on != off and 0 < minute <= 100:
            entries[on]['on'].append(minute)
            entries[off]['off'].append(minute)
    return out


def lineups(text):
    """{team: line-up} for each 'Team: fifteen names' block, in page order."""
    out = {}
    heads = list(re.finditer(rf'(?<![A-Za-z])({TEAM})\s*:', text))
    for i, m in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
        lines = text[m.end():end].strip().split('\n')
        first, *rest = re.split(r'\b(?:Replacements?|Reps|Subs)\b', lines[0], maxsplit=1)
        same = rest[0] if rest else ''
        if first.count(',') + first.count(';') < 13:
            continue
        bench = same
        if not bench and len(lines) > 1 and re.match(r'(?i)(replacements?|reps|subs)\b', lines[1]):
            bench = lines[1]
            if re.fullmatch(r'(?i)\w+\s*(\(from\))?\s*:?', bench) and len(lines) > 2:
                bench += lines[2]
        bench = re.sub(r'(?i)^\W*(replacements?|reps|subs)?\s*(\(from\))?\s*:?', '', bench.strip(' :'))
        bench = re.split(r'\b(?:Referee|Att|Scorers)\b', bench)[0]
        team = TEAM_OF[m[1].lower()]
        side = lineup(first, bench)
        if side and team not in out:
            out[team] = side
    return out


def kind_of(label):
    s = label.lower()
    if s.startswith('penalty tr'):
        return 'penalty_tries'
    if s.startswith('t'):
        return 'tries'
    if s.startswith('c'):
        return 'conversions'
    return 'drop_goals' if s.startswith('d') else 'penalties'


def scorers(seg):
    """[(name or None, count)] from the text after one label."""
    out = []
    for part in re.split(r',|;|\band\b|&', seg):
        m = re.match(r"\s*([A-Za-z][A-Za-z .'’\-]*?)\s*(?:\(\s*(\d+)\s*\)|(\d+))?\s*[.;:]?\s*$", part)
        if not m or len(m[1].split()) > 4:
            break
        out.append((tidy(m[1]), int(m[2] or m[3] or 1)))
    return out


def blocks(text):
    """Scorer blocks as (team or None, {kind: [names]}). Penalty tries go under their own kind."""
    out, team, cur = [], None, None

    def close():
        nonlocal cur
        if cur:
            out.append((team, cur))
        cur = None

    # A line can run on into the other side's scorers.
    text = re.sub(rf'(?<=[.;]) (?=(?:{TEAM})\s*:)', '\n', text)
    for line in text.split('\n'):
        line = line.lstrip('>|- ')
        head = re.match(rf'(?i)(?:scorers\s*:\s*)?({TEAM})\s*(?:\(\d+\)\s*\d+\s*:?|:(?=\s*$)|:(?=\s*(?:{LABEL.pattern[4:]})))', line)
        if head:
            close()
            team, line = TEAM_OF[head[1].lower()], line[head.end():]
        line = re.sub(r'(?i)^scorers\s*:\s*', '', line)
        labels = list(LABEL.finditer(line))
        if not labels or line[:labels[0].start()].strip():
            if not head:
                close()
                team = None
            continue
        for i, m in enumerate(labels):
            kind = kind_of(m[1])
            found = scorers(line[m.end():labels[i + 1].start() if i + 1 < len(labels) else len(line)])
            if cur and (kind in cur or (kind == 'tries' and set(cur) - {'penalty_tries'})):
                close()
                team = None
            cur = cur or {}
            cur[kind] = []
            for name, n in found:
                if 'penalty' in name.lower():
                    cur.setdefault('penalty_tries', []).extend([None] * n)
                else:
                    cur[kind] += [name] * n
    close()
    return out


def match_scorers(found, match, teams):
    """Events for both sides if exactly one reading of the blocks adds up to the score."""
    options = {}
    for s in ('home', 'away'):
        own = [b for t, b in found if t == match[s]['team']] or [b for t, b in found if t is None]
        options[s] = own + ([{}] if match[s]['score'] == 0 else [])
    good = []
    for h, a in itertools.product(options['home'], options['away']):
        if h is a:
            continue
        ex = {}
        for s, block in (('home', h), ('away', a)):
            names = [e['name'] for e in teams.get(match[s]['team'], {}).values()]
            ex[s] = {k: [None if k == 'penalty_tries' else [find(n, names) or n, None] for n in v]
                     for k, v in block.items()}
        ev = accept(ex, match)
        if ev and ev not in good:
            good.append(ev)
    return good[0] if len(good) == 1 else None


def summary(ev):
    return sorted((e['type'], surname(e['player'] or '')) for e in ev)


def main(folder, dry_run):
    seasons = {p.stem: load_matches(p) for p in sorted((REPO / 'json').glob('celtic-200[1-8]-*.json'))}
    stats = collections.Counter()
    done = set()
    for path in sorted(Path(folder).rglob('*.stm')):
        raw = path.read_text(encoding='latin-1')
        date = re.search(r'OriginalPublicationDate" content="(\d{4})/(\d\d)/(\d\d)', raw)
        if not date:
            continue
        date = datetime.date(*map(int, date.groups()))
        text = clean(raw)
        teams = lineups(text)
        found = blocks(text)
        labelled = set(teams) if len(teams) == 2 else set(teams) | {t for t, _ in found if t}
        near = [(season, m) for season, ms in seasons.items() for m in ms
                if {m['home']['team'], m['away']['team']} >= labelled and len(labelled) == 2
                and abs((datetime.date.fromisoformat(m['date'][:10]) - date).days) <= 3]
        if len(near) != 1:
            if teams or found:
                print('no match held:', path.stem, date, sorted(labelled))
                stats['report without a match'] += 1
            continue
        season, m = near[0]
        key = (season, m['date'], m['home']['team'])
        if key in done:
            continue
        done.add(key)
        stats['matches'] += 1
        url = 'http://news.bbc.co.uk/' + path.as_posix().split('news.bbc.co.uk/', 1)[-1]
        for s in ('home', 'away'):
            side = teams.get(m[s]['team'])
            if side and not m[s].get('lineup'):
                m[s]['lineup'] = side
                m['lineup_source'], m['lineup_url'] = 'bbc.co.uk', url
                stats['line-ups added'] += 1
            elif not side:
                print('no line-up:', path.stem, m['date'][:10], m[s]['team'])
        ev = match_scorers(found, m, teams)
        held = any(m[s].get('scores') for s in ('home', 'away'))
        if ev and not held:
            for s in ev:
                m[s]['scores'] = ev[s]
            m['events_source'], m['events_url'] = 'bbc.co.uk', url
            stats['matches given scorers'] += 1
        elif ev:
            same = all(summary(ev[s]) == summary(m[s].get('scores', [])) for s in ev)
            stats['scorers already held, ' + ('agree' if same else 'differ')] += 1
            if not same:
                print('differs from held:', path.stem, m['date'][:10], m['home']['team'], m['away']['team'])
        else:
            stats['no scorers that add up' + (' (already held)' if held else '')] += 1
            if found and not held:
                print('scorers do not add up:', path.stem, m['date'][:10], m['home']['team'], m['home']['score'],
                      m['away']['score'], m['away']['team'])
        for field, pattern in (('referee', r"(?m)Referee\s*:?\s*:\s*([A-Z][A-Za-z'’ ]+?)\s*(?:\(|\.|$)"),
                               ('attendance', r'(?m)\bAtt(?:endance)?\s*:\s*([\d,]{3,})')):
            hit = re.search(pattern, text)
            if hit and not m.get(field):
                value = hit[1].strip()
                m[field] = int(value.replace(',', '')) if field == 'attendance' else value
                stats[f'{field} added'] += 1
    if not dry_run:
        for season, matches in seasons.items():
            if any(k[0] == season for k in done):
                save_matches(REPO / 'json' / f'{season}.json', matches)
    for k, v in sorted(stats.items()):
        print(f'{k}: {v}')


if __name__ == '__main__':
    args = [a for a in sys.argv[1:] if a != '--dry-run']
    main(args[0], '--dry-run' in sys.argv)
