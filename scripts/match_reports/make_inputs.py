import json, find_reports as F
S = json.loads((F.WORK / 'sample.json').read_text()); key = {}
(F.WORK / 'inputs').mkdir(exist_ok=True); (F.WORK / 'outputs').mkdir(exist_ok=True)
for i, (k, x) in enumerate([(k, x) for k in ('gap', 'validation') for x in S[k]]):
    m = x['match']; mid = f'r{i:02d}'; key[mid] = {**x, 'set': k}
    (F.WORK / f'inputs/{mid}.txt').write_text(
        f"MATCH: {m['date'][:10]} | home: {m['home']['team']} {m['home']['score']} | away: {m['away']['team']} {m['away']['score']}\n\nREPORT:\n{F.article(x['url'])}\n")
(F.WORK / 'key.json').write_text(json.dumps(key))
