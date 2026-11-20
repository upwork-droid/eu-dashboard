"""Turn the tobacco screen into the files the dashboard reads (same files as the Japan 3_tobacco_ties/).

Run:  python3 scripts/to_dashboard.py      (from anywhere; needs openpyxl; re-run after rebuilding the screen)

Reads   output/EU_MEPs_tobacco_screen.xlsx  (sheets Evidence, MEPs, Weights)
        5_speeches/speeches_classified.csv
Writes  (in 3_tobacco_ties/, read by 2_dashboard/build_map.py)
        evidence.csv            one row per piece of evidence: mep id, name, leaning, strength, evidence type, date, what, source, found via
        plenary_summaries.csv   one row per MEP who spoke on tobacco in plenary: leaning, summary, date, source, speeches, first/last year
        searched.csv            the MEPs this screen covered (the 374 in-scope MEPs), so "nothing found" differs from "not searched"

Rules (the screen's own scoring, see README "Scoring"):
- current (10th) term only; items with count factor 0 (coverage of something already counted) and neutral items are left out
- leaning from the signal code; strength = "strong" when the signal's weight on the Weights sheet is 2 or more (either side), else "some"
"""
import csv, os, collections, openpyxl
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
wb = openpyxl.load_workbook(os.path.join(ROOT, 'output', 'EU_MEPs_tobacco_screen.xlsx'), read_only=True, data_only=True)
def sheet(name):
    rows = list(wb[name].iter_rows(values_only=True))
    return [dict(zip(rows[0], r)) for r in rows[1:] if any(v not in (None, '') for v in r)]
s = lambda v: '' if v is None else str(v).strip()

CODES = {   # signal code -> (leaning, evidence type shown on the dashboard)
    'IND': ('industry-aligned', 'Meeting: tobacco company'),
    'TRADE': ('industry-aligned', 'Meeting: tobacco/nicotine trade association'),
    'RETAIL': ('industry-aligned', 'Meeting: tobacco retailers association'),
    'PROXY_TOB': ('industry-aligned', 'Meeting: front group (tobacco topic)'),
    'PROXY_OTHER': ('industry-aligned', 'Meeting: front group (other topic)'),
    'CONSULT': ('industry-aligned', 'Meeting: lobbying firm with a tobacco client'),
    'HEALTH': ('tobacco-control', 'Meeting: health / tobacco-control group'),
    'EVENT_IND': ('industry-aligned', 'Industry conference speaker'),
    'Q_INDUSTRY': ('industry-aligned', 'Question (industry framing)'),
    'Q_HEALTH': ('tobacco-control', 'Question (health framing)'),
    'SPEECH_IF': ('industry-aligned', 'Plenary speech (industry line)'),
    'SPEECH_GROW': ('industry-aligned', 'Plenary speech (tobacco growers)'),
    'SPEECH_TAX': ('industry-aligned', 'Plenary speech (against EU tobacco tax)'),
    'SPEECH_HF': ('tobacco-control', 'Plenary speech (health line)'),
    'SPEECH_MIXED': ('mixed', 'Plenary speech (mixed)'),
    'PRESS_IF': ('industry-aligned', 'Trade press (industry line)'),
    'PRESS_HF': ('tobacco-control', 'Trade press (health line)'),
}
WEIGHT = {s(r['Code']): float(r['Weight per item']) for r in sheet('Weights') if r.get('Code') and isinstance(r.get('Weight per item'), (int, float))}

def write(name, cols, rows):
    with open(os.path.join(ROOT, name), 'w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, cols); w.writeheader(); w.writerows(rows)
    print(f'{name}: {len(rows)} rows')

# evidence.csv
ev, skipped = [], collections.Counter()
for r in sheet('Evidence'):
    code = s(r['Signal code'])
    if s(r['Current term']).lower() != 'yes': skipped['earlier term'] += 1; continue
    if code not in CODES: skipped[f'neutral ({code})'] += 1; continue
    if r['Count factor'] in (0, '0', 0.0): skipped['already counted (factor 0)'] += 1; continue
    lean, typ = CODES[code]
    cap = s(r['Capacity'])
    what = ': '.join(x for x in (s(r['Organisation / outlet']), s(r['Topic / question / headline'])) if x)
    if cap and cap not in ('Member', 'Author'): what += f' (as {cap.lower()})'
    ev.append({'mep id': s(r['MEP id']), 'name': s(r['MEP']), 'leaning': lean, 'strength': 'strong' if abs(WEIGHT.get(code, 0)) >= 2 else 'some',
               'evidence type': typ, 'date': s(r['Date'])[:10], 'what': what, 'source': s(r['Link']), 'found via': 'public record'})
write('evidence.csv', ['mep id', 'name', 'leaning', 'strength', 'evidence type', 'date', 'what', 'source', 'found via'], ev)
print('  left out:', dict(skipped))

# plenary_summaries.csv
LEAN = {'IF': 'industry-aligned', 'TAX': 'industry-aligned', 'GROW': 'industry-aligned', 'HF': 'tobacco-control', 'MIXED': 'mixed'}
by = collections.defaultdict(list)
for r in csv.DictReader(open(os.path.join(ROOT, '5_speeches', 'speeches_classified.csv'), encoding='utf-8-sig')):
    if r.get('id'): by[r['id']].append(r)
ps = []
for mid, sp in by.items():
    sp.sort(key=lambda r: r['date'])
    leans = {LEAN.get(r['stance'].strip().upper(), 'neutral') for r in sp}
    last = sp[-1]
    ps.append({'mep id': mid, 'name': last['speaker'], 'leaning': leans.pop() if len(leans) == 1 else 'mixed',
               'summary': ' | '.join(f"{r['date']} ({r['debate']}): {r['summary']}" for r in sp),
               'quote english': '', 'quote date': last['date'], 'source': last['link'], 'speeches': len(sp),
               'first year': sp[0]['date'][:4], 'last year': last['date'][:4]})
write('plenary_summaries.csv', ['mep id', 'name', 'leaning', 'summary', 'quote english', 'quote date', 'source', 'speeches', 'first year', 'last year'], ps)

# searched.csv
sr = [{'mep id': s(r['MEP id']), 'name': s(r['MEP']), 'scope': 'tobacco screen, 12 countries x 7 committees (Oct 2026)'} for r in sheet('MEPs') if r.get('MEP id')]
write('searched.csv', ['mep id', 'name', 'scope'], sr)

# ---- the rest of the verified record (added 18 Nov 2026): shown on the member view, not scored, not used for the seat-chart colours
# record_extra.csv   evidence rows left out of evidence.csv: earlier term, neutral mentions, coverage of an item already counted
KIND_LEAN = {**{k: v[0] for k, v in CODES.items()}}
ex = []
for r in sheet('Evidence'):
    code = s(r['Signal code']); cur = s(r['Current term']).lower() == 'yes'
    if cur and code in CODES and r['Count factor'] not in (0, '0', 0.0): continue        # already in evidence.csv
    kind = 'earlier term' if not cur else ('already counted' if code in CODES else 'neutral')
    ex.append({'mep id': s(r['MEP id']), 'name': s(r['MEP']), 'kind': kind, 'leaning': KIND_LEAN.get(code, 'neutral'),
               'signal': s(r['Signal']), 'date': s(r['Date'])[:10], 'capacity': s(r['Capacity']),
               'organisation': s(r['Organisation / outlet']), 'what': s(r['Topic / question / headline']), 'source': s(r['Source']), 'link': s(r['Link'])})
write('record_extra.csv', ['mep id', 'name', 'kind', 'leaning', 'signal', 'date', 'capacity', 'organisation', 'what', 'source', 'link'], ex)

# screen_meps.csv   the screen's own result per MEP (MEPs sheet): tier, score, rank in country, distinct organisations met, notes
M = sheet('MEPs')
col = lambda r, start: next((r[k] for k in r if k and str(k).startswith(start)), None)
sm = [{'mep id': s(r['MEP id']), 'name': s(r['MEP']), 'country': s(r['Country']), 'committees': s(r['Committees (7 in scope)']), 'fisc': s(r.get('FISC')),
       'tier': s(r['Tier']), 'score': s(r['Score']), 'rank in country': s(r['Rank in country']), 'distinct industry orgs': s(r['Distinct industry orgs met']),
       'earlier record': s(r['Earlier record (not scored)']), 'reviewer note': s(r['Reviewer note']), 'national context': s(r['National context'])} for r in M if r.get('MEP id')]
write('screen_meps.csv', list(sm[0].keys()), sm)

# screen_entities.csv, screen_checked.csv, screen_about.csv   method sheets, shown once on the Tobacco page
for name, sh in (('screen_entities.csv', 'Entities'), ('screen_checked.csv', 'Checked'), ('screen_about.csv', 'About')):
    rows = list(wb[sh].iter_rows(values_only=True)); hdr = [s(h) for h in rows[0]]
    if sh == 'About': hdr = ['item', 'text']
    else: rows = rows[1:]
    write(name, hdr, [dict(zip(hdr, [s(v) for v in r])) for r in rows if any(v not in (None, '') for v in r)])
