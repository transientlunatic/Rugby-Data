import json, collections, unicodedata, find_reports as F, rules
P = dict(tries=5, conversions=2, penalties=3, drop_goals=3, penalty_tries=5)
KINDS = list(P)

def points(side): return sum(P[k] * len(side.get(k, [])) for k in KINDS)
def reconciles(ex, m):
    if not ex: return False
    for s in ('home', 'away'):
        pts, target = points(ex[s]), m[s]['score']
        # since 2017 a penalty try is worth 7 with no conversion
        if pts != target and pts + 2 * len(ex[s].get('penalty_tries', [])) != target: return False
    return True

def norm(n): return unicodedata.normalize('NFKD', n or '?').encode('ascii', 'ignore').decode().lower().replace("'", '').split()[-1]
def held(m, s):
    out = {k: [] for k in KINDS}
    for e in m[s].get('scores', []):
        t = e['type'].lower().replace('_', ' ')
        k = ('penalty_tries' if 'penalty try' in t else 'tries' if t == 'try' else 'conversions' if t.startswith('conv')
             else 'drop_goals' if 'drop' in t else 'penalties')
        out[k].append([e.get('player'), e.get('minute')])
    return out

def compare(ex, m):
    c = collections.Counter()
    for s in ('home', 'away'):
        h = held(m, s)
        for k in ('tries', 'conversions', 'penalties', 'drop_goals'):
            c[f'{k} held'] += len(h[k]); c[f'{k} hit'] += min(len(h[k]), len(ex[s][k])); c[f'{k} extra'] += max(0, len(ex[s][k]) - len(h[k]))
        a = collections.Counter(norm(p) for p, _ in h['tries']); b = collections.Counter(norm(p) for p, _ in ex[s]['tries'])
        c['try scorer hit'] += sum((a & b).values())
        mins = [mm for _, mm in h['tries']]
        for _, mm in ex[s]['tries']:
            if mm is not None:
                c['minute given'] += 1; c['minute within 2'] += any(x is not None and abs(x - mm) <= 2 for x in mins)
    return c

def held_ok(m): return reconciles({s: held(m, s) for s in ('home', 'away')}, m)

if __name__ == '__main__':
    res = {}; KEY = json.loads((F.WORK / 'key.json').read_text())
    for mid, x in KEY.items():
        m = x['match']; teams = {s: [k.replace('-', ' ') for k in F.keys(m[s]['team'])] + [m[s]['team']] for s in ('home', 'away')}
        text = (F.WORK / f'inputs/{mid}.txt').read_text().split('REPORT:\n', 1)[1]
        r = rules.timeline(text, teams)
        if not reconciles(r, m): r = rules.block(text, teams) or r
        h = json.loads((F.WORK / f'outputs/{mid}.json').read_text())
        for s in h:
            for k in KINDS: h[s].setdefault(k, [])
        res[mid] = (x, m, r, h)
    for st in ('gap', 'validation'):
        rows = [(i, v) for i, v in res.items() if v[0]['set'] == st]
        ok = lambda ex, m: reconciles(ex, m)
        nr = sum(ok(v[2], v[1]) for _, v in rows); nh = sum(ok(v[3], v[1]) for _, v in rows)
        either = sum(ok(v[2], v[1]) or ok(v[3], v[1]) for _, v in rows)
        print(f'{st}: n={len(rows)} rules reconciles {nr}, haiku {nh}, either {either}')
        if st == 'validation':
            print('  held events themselves reconcile:', sum(held_ok(v[1]) for _, v in rows))
            for name, idx in (('haiku', 3), ('rules', 2)):
                for label, flt in (('all', lambda v: v[idx]), ('reconciled', lambda v: ok(v[idx], v[1]))):
                    c = sum((compare(v[idx], v[1]) for _, v in rows if flt(v) and held_ok(v[1])), collections.Counter())
                    n = sum(1 for _, v in rows if flt(v) and held_ok(v[1]))
                    print(' ', name, label, n, dict(sorted(c.items())))
    for i, (x, m, r, h) in res.items():
        print(i, x['set'][:3], m['date'][:10], m['home']['score'], m['away']['score'],
              'R', (points(r['home']), points(r['away'])) if r else None, 'H', (points(h['home']), points(h['away'])))
