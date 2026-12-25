"""Find club-site match reports for Celtic League matches and keep those that state the final score."""
import collections, datetime as dt, html, json, re, time, pathlib, random, requests, threading

REPO = pathlib.Path(__file__).resolve().parents[2]
WORK = pathlib.Path(__file__).resolve().parent / 'work'  # git-ignored: report text is copyrighted
CACHE = WORK / 'cache'
SITES = ['www.munsterrugby.ie', 'www.irishrugby.ie', 'www.leinsterrugby.ie']
AGENT = {'User-Agent': 'match-report-prototype'}

def site_urls(host, pages=14):
    """Article URLs from a club site's sitemap, cached. irishrugby.ie needs about ten pages to get past 2008."""
    f = CACHE / f'{host}.urls'
    if not f.exists():
        out = []
        for page in range(1, pages + 1):
            time.sleep(4)
            found = re.findall(r'<loc>([^<]+)', requests.get(f'https://{host}/sitemap.xml?page={page}', timeout=90, headers=AGENT).text)
            if not found: break
            out += found
        CACHE.mkdir(parents=True, exist_ok=True)
        f.write_text('\n'.join(out))
    return f.read_text().split()

ALIASES = {'munster': ['munster'], 'leinster': ['leinster'], 'ulster': ['ulster'], 'connacht': ['connacht'],
           'ospreys': ['ospreys'], 'glasgow': ['glasgow', 'warriors'], 'edinburgh': ['edinburgh'],
           'scarlets': ['scarlets', 'llanelli'], 'dragons': ['dragons'], 'cardiff': ['cardiff', 'blues'],
           'borders': ['borders', 'reivers'], 'celtic warriors': ['celtic-warriors', 'warriors'], 'neath': ['neath'],
           'swansea': ['swansea'], 'newport': ['newport', 'dragons'], 'bridgend': ['bridgend'],
           'pontypridd': ['pontypridd', 'ponty'], 'ebbw vale': ['ebbw'], 'caerphilly': ['caerphilly']}
NOT_REPORT = re.compile(r'team-|preview|ticket|u21|u20|u19|-a-|women|schools|youth|squad|line-?up|to-face|ahead|prepare')
def cardiff_entries():
    """Cardiff's news URLs carry no date, so use the sitemap's lastmod (the publication date for old posts)."""
    f = CACHE / 'www.cardiffrugby.wales.tsv'
    if not f.exists():
        out = []
        for n in ('', '2'):
            time.sleep(10)  # their robots.txt asks for this
            xml = requests.get(f'https://www.cardiffrugby.wales/post-sitemap{n}.xml', timeout=90, headers=AGENT).text
            out += re.findall(r'<loc>([^<]+)</loc>\s*<lastmod>([^<T]+)', xml)
        CACHE.mkdir(parents=True, exist_ok=True)
        f.write_text('\n'.join(f'{u}\t{d}' for u, d in out))
    return [line.split('\t') for line in f.read_text().splitlines()]

BY_DATE = {}
LOCK = threading.Lock()

def index():
    with LOCK:
        if not BY_DATE:
            entries = []
            for u in (u for h in SITES for u in site_urls(h)):
                m = re.search(r'/(\d{4})/(\d\d)/(\d\d)/(.+)$', u)
                if m:
                    entries.append((dt.date(int(m[1]), int(m[2]), int(m[3])), m[4], u))
            entries += [(dt.date.fromisoformat(d), u.rstrip('/').split('/')[-1], u) for u, d in cardiff_entries() if d < '2009']
            for day, slug, u in entries:
                if not NOT_REPORT.search(slug):
                    BY_DATE.setdefault(day, []).append((slug, u))
    return BY_DATE

def keys(team):
    t = team.lower()
    return next((v for k, v in ALIASES.items() if k in t), [t.split()[0]])

def matches(first=2001, last=2019):
    for f in sorted(REPO.glob('json/celtic-*.json')):
        if not first <= int(f.stem.split('-')[1]) <= last: continue
        d = json.loads(f.read_text())
        for m in d if isinstance(d, list) else []:
            if m['home'].get('score') is not None:
                yield f.stem, m

def candidates(m):
    day = dt.date.fromisoformat(m['date'][:10]); out = []
    for off in range(0, 3):
        for slug, u in index().get(day + dt.timedelta(off), []):
            n = sum(any(k in slug for k in keys(m[s]['team'])) for s in ('home', 'away'))
            if n or 'report' in u: out.append((-n, off, u))
    return [u for *_, u in sorted(out)][:6]

HOSTS = collections.defaultdict(threading.Lock)

def article(url):
    host = url.split('/')[2]
    cache = CACHE / (re.sub(r'\W+', '_', url.split('//')[1])[:200] + '.txt')
    with HOSTS[host]:
        if not cache.exists():
            time.sleep(10 if 'cardiff' in host else 3)
            r = requests.get(url, timeout=40, headers=AGENT)
            if r.status_code == 429:
                raise RuntimeError(f'rate limited by {host}')
            body = (re.search(r'(?s)<article.*?</article>', r.text)
                    or re.search(r'(?s)<div class="entry-content.*?(?=<footer|class="wp-block-query)', r.text))
            t = body[0] if body else ''
            t = re.sub(r'(?s)<(script|style|svg).*?</\1>', ' ', t)
            t = re.sub(r'</(p|div|li|h\d|tr)>|<br[^>]*>', '\n', t)
            t = html.unescape(re.sub(r'<[^>]+>', ' ', t))
            CACHE.mkdir(parents=True, exist_ok=True)
            cache.write_text(re.sub(r'[ \t\xa0]+', ' ', re.sub(r'\s*\n\s*', '\n', t)).strip())
        return cache.read_text()

def states_result(text, m):
    a, b = m['home']['score'], m['away']['score']
    both = re.search(rf'\b{a}\b', text) and re.search(rf'\b{b}\b', text)
    named = all(any(k.replace('-', ' ') in text.lower() for k in keys(m[s]['team'])) for s in ('home', 'away'))
    return bool(both and named and len(text) > 600)

def has_events(m): return any(m[s].get('scores') for s in ('home', 'away'))

def find(m):
    """Longest candidate article that names both teams and both final scores."""
    hits = [(len(t), u) for u in candidates(m) for t in [article(u)] if states_result(t, m)]
    return max(hits)[1] if hits else None

if __name__ == '__main__':
    rng = random.Random(1)
    allm = list(matches(2001, 2019))
    gap = [(s, m) for s, m in allm if not has_events(m) and int(s.split('-')[1]) <= 2008]
    withc = [x for x in gap if candidates(x[1])]
    irish = [x for x in gap if any(p in (x[1]['home']['team'] + x[1]['away']['team']) for p in ('Munster', 'Leinster', 'Ulster', 'Connacht'))]
    print(f'gap matches {len(gap)}, involving an Irish province {len(irish)}, with a candidate URL {len(withc)}')
    sample = rng.sample(gap, 40); found = []
    for s, m in sample:
        u = find(m)
        if u: found.append({'season': s, 'url': u, 'match': m})
    print(f'random gap sample: {len(found)}/40 have a usable report')
    truth = [(s, m) for s, m in allm if has_events(m) and candidates(m)]
    rng.shuffle(truth); val = []
    for s, m in truth:
        u = find(m)
        if u: val.append({'season': s, 'url': u, 'match': m})
        if len(val) == 16: break
    print(f'validation matches {len(val)}')
    json.dump({'gap': found, 'validation': val, 'counts': [len(gap), len(irish), len(withc), len(found)]}, (WORK / 'sample.json').open('w'))
