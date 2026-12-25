"""Deterministic extractor for the two common structured layouts: a labelled scorers block and a running-score timeline."""
import re
LABEL = r'(Tries|Try|Conversions?|Cons?|Penalties|Penalty Tr(?:y|ies)|Penalty|Pens?|Drop[ -]?[Gg]oals?|Drop gls?|Drops?|DGs?)\s*[:\-–]'
KIND = lambda s: ('penalty_tries' if 'penalty tr' in s.lower() else 'tries' if s.lower().startswith('tr') else
                  'conversions' if s.lower().startswith('con') else 'drop_goals' if s.lower().startswith(('drop', 'dg')) else 'penalties')
def empty(): return {k: [] for k in ('tries', 'conversions', 'penalties', 'drop_goals', 'penalty_tries')}
def surname(n): return n.strip(' .;,').split()[-1] if n.strip(' .;,') else None

def items(seg):
    out = []
    for part in re.split(r',|\band\b|&', seg):
        m = re.match(r'\s*([^\d(]*?)\s*(?:\((\d+)\)|(\d+))?\s*[.;]?\s*$', part)
        if m and m[1].strip(): out += [[surname(m[1]), None]] * int(m[2] or m[3] or 1)
    return out

def block(text, teams):
    """teams: {'home': [aliases], 'away': [aliases]}"""
    start = re.search(r'(?i)\bscorers?\b\s*:?', text)
    if not start: return None
    res, side, found = {s: empty() for s in teams}, None, False
    names = '|'.join(re.escape(a) for al in teams.values() for a in al)
    for line in text[start.end():].split('\n')[:14]:
        if re.match(r'(?i)\s*time ?line', line) or (found and not re.search(rf'(?i)\b(?:{names})\b|{LABEL}', line)): break
        if found and len(line) > 300: break
        if re.match(r'\s*(?:%s)\s*:\s*\d+\s+[A-Z]|\s*Replacements' % names, line, re.I): break
        toks = re.split(rf'(?i)((?:\b(?:{names})\b)(?:\s*\(\d+\))?\s*:?|\b{LABEL})', line)
        kind = None
        for i, t in enumerate(toks):
            if t is None or not t.strip(): continue
            team = next((s for s, al in teams.items() if re.match(rf'(?i)(?:{"|".join(al)})\b', t.strip())), None)
            lab = re.fullmatch(LABEL, t.strip(), re.I)
            if team: side, kind = team, None
            elif lab: kind = KIND(lab[1])
            elif kind and side:
                if re.fullmatch(LABEL[:-len(r'\s*[:\-–]')], t.strip(), re.I): continue
                new = items(t); res[side][kind] += new; found |= bool(new); kind = None
    return res if found else None

def timeline(text, teams):
    res = {s: empty() for s in teams}; n = 0
    pat = r'(\d+)(?:\(\+\d+\))?\s*min(?:ute)?s?\s*[-–]\s*([A-Za-z ]+?)\s+(penalty try|try|conversion|penalty|drop goal)\s*:\s*([^-–;]*?)\s*[-–]\s*\d+\s*[-–]\s*\d+'
    for minute, team, kind, who in re.findall(pat, text):
        side = next((s for s, al in teams.items() if any(a.lower() in team.lower() for a in al)), None)
        if not side: continue
        k = {'penalty try': 'penalty_tries', 'try': 'tries', 'conversion': 'conversions', 'penalty': 'penalties', 'drop goal': 'drop_goals'}[kind.lower()]
        res[side][k].append(int(minute) if k == 'penalty_tries' else [surname(who), int(minute)]); n += 1
    return res if n else None
