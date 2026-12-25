"""Find a report for every match without events and write one extraction input per hit."""
import concurrent.futures
import json
import find_reports as F

(F.WORK / 'all' / 'inputs').mkdir(parents=True, exist_ok=True)
(F.WORK / 'all' / 'outputs').mkdir(parents=True, exist_ok=True)
gap = [(s, m) for s, m in F.matches(2001, 2008) if not F.has_events(m) and int(s.split('-')[1]) <= 2008]
F.index()


def search(item):
    i, (season, m) = item
    for u in F.candidates(m):
        try:
            F.article(u)
        except Exception as e:  # one bad page must not stop the run
            print('error', i, type(e).__name__, e, flush=True)
            return i, season, m, None
    return i, season, m, F.find(m)


key = {}
with concurrent.futures.ThreadPoolExecutor(8) as pool:
    for done, (i, season, m, url) in enumerate(pool.map(search, enumerate(gap)), 1):
        if url:
            mid = f'm{i:03d}'
            key[mid] = {'season': season, 'url': url, 'match': m}
            (F.WORK / 'all' / 'inputs' / f'{mid}.txt').write_text(
                f"MATCH: {m['date'][:10]} | home: {m['home']['team']} {m['home']['score']} | "
                f"away: {m['away']['team']} {m['away']['score']}\n\nREPORT:\n{F.article(url)}\n")
            (F.WORK / 'all' / 'key.json').write_text(json.dumps(key))
        if done % 50 == 0:
            print(done, len(gap), 'found', len(key), flush=True)
print('done', len(key), 'of', len(gap))
