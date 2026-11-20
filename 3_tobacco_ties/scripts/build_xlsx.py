import pandas as pd, re, unicodedata
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo
from openpyxl.formatting.rule import CellIsRule, FormulaRule

d = pd.read_pickle('meps2.pkl')
S = d[d.n7.str.len() > 0].copy()
COM7 = ['SANT','INTA','SEDE','ENVI','AGRI','LIBE','ECON']
ROLE = {'M':'member','S':'substitute','V':'vice-chair','C':'chair'}
def coms(s):
    out = []
    for x in (s or '').split(','):
        if not x: continue
        c, r = x.split(':'); out.append((c, r))
    return out
S['committees'] = S.com.apply(lambda s: ', '.join(f"{c} ({ROLE[r]})" for c, r in coms(s) if c in COM7))
S['fisc'] = S.com.apply(lambda s: next((ROLE[r] for c, r in coms(s) if c == 'FISC'), ''))
S['name'] = S.first_name + ' ' + S.last_name
CNAME = {'DEU':'Germany','ITA':'Italy','FRA':'France','ESP':'Spain','POL':'Poland','ROU':'Romania','CZE':'Czechia','PRT':'Portugal','GRC':'Greece','SWE':'Sweden','HUN':'Hungary','LTU':'Lithuania'}
S['country'] = S.country_code.map(CNAME)
NAT = {'SWE':'Snus/nicotine pouches are a Swedish national issue (Swedish Match, now PMI-owned)',
       'PRT':'Tabaqueira (PMI) in Portugal; tobacco manufacturing in the Azores',
       'ITA':'Tobacco growing and cigar making in Italy; PMI factory near Bologna',
       'GRC':'Tobacco growing in northern Greece; Papastratos (PMI)',
       'POL':'Large cigarette manufacturing and tobacco growing in Poland',
       'ESP':'Tobacco growing in Extremadura; manufacturing in the Canary Islands',
       'ROU':'PMI, BAT and JTI factories in Romania',
       'CZE':'PMI factory in Kutná Hora',
       'LTU':'PMI factory in Klaipėda',
       'DEU':'Several cigarette factories in Germany (PMI, Reemtsma/Imperial, JTI, BAT)'}
S['national_context'] = S.country_code.map(NAT).fillna('')
NOTES = {
 256811: 'Read with caution: as Lithuania\'s health minister (2016–2020) he led strict tobacco and alcohol control; also met health groups and voted against his own group on the 17 Jun 2026 tax opinion. Industry meetings likely part of SANT/TPD work.',
 106936: 'Transparency campaigner: the PMI meeting is titled "Observing tobacco lobbying"; he was rapporteur meeting Contre-feu on "Tobacco lobby in the EU". Not an industry tie.',
 257126: 'Shadow rapporteur on the tobacco tax file: many meetings are role-driven (counted at half weight). At the Nov 2025 FISC hearing relayed growers\' and manufacturers\' job warnings. Also met the Smoke Free Partnership.',
 261038: 'Rapporteur on the tobacco tax "structure and rates" report in ECON – meetings and press interviews role-driven (half weight).',
 257039: 'Extremadura (main Spanish tobacco-growing region); also met health groups twice.',
 123562: 'Keynote at the World Nicotine Congress (Brussels, Mar 2026; sponsors incl. BAT, JTI, Imperial). Swedish snus/pouch advocacy is cross-party national policy in Sweden – compare with other Swedish MEPs, not across countries.',
 257090: 'Panellist at the World Nicotine Congress (Brussels, Mar 2026) on "Sustainability Narratives in Tobacco". Swedish snus/pouch advocacy is cross-party national policy in Sweden – compare with other Swedish MEPs, not across countries.',
 197404: 'Only Swedish SANT member; her press quotes defend snus and risk-differentiated rules. Swedish snus/pouch advocacy is cross-party national policy in Sweden – compare with other Swedish MEPs, not across countries.',
 257089: 'Swedish snus/pouch advocacy is cross-party national policy in Sweden – compare with other Swedish MEPs, not across countries.',
 124713: 'Several questions on illicit trade, health taxes and the neutrality of Commission studies – recurring industry themes; plus meetings with Imperial, ECMA and the Taxpayers Association of Europe.',
 197607: 'Most meetings of any in-scope MEP (BAT x4, JTI, Imperial, PMI, Sigaro Toscano x3, Considerate Pouchers); co-signed the question attacking the TPD evaluation study; spoke at two industry-sponsored conferences (GTNF Athens 2024, World Nicotine Congress keynote 2026) and argued for risk reduction in plenary.',
 257137: 'EPP lead on the tobacco-tax file in ECON (press interview counted at half weight); keynote at the World Nicotine Congress (Brussels, Mar 2026; sponsors incl. BAT, JTI, Imperial).',
 256924: 'As Paris mayoral candidate, was first to ask the Paris tobacconists\' president for a meeting (Le Monde du Tabac, 19 Jan 2026).',
 256921: 'Mixed record: deplored the failed smoke-free resolution (Le Monde du Tabac, Dec 2024) but told Euronews the EPP backed removing e-cigarettes from it; mixed plenary speech.',
 197402: 'Swedish snus/pouch defence (EU Reporter, Nov 2024, citing Sveriges Radio) – compare with other Swedish MEPs.',
 2341: 'Earlier record only: as Kangaroo Group president hosted harm-reduction events (EU Reporter, 2020–21).',
 1927: 'Physician and EPP health spokesperson; argued in plenary (Nov 2024) and to Filter (Sep 2024) that e-cigarettes help heavy smokers. Earlier: attended World Vapers\' Alliance campaign launches (2021–22).',
}
S['note'] = S.id.map(NOTES).fillna('')

# ---------------- evidence ----------------
m = pd.read_csv('raw/meetings.txt', sep='|', header=None, names=['id','date','cat','cap','att','title'], dtype={'id':int}).drop_duplicates()
TOBTOPIC = re.compile(r'tobac|tabac|tabak|tabaco|nicotin|nikotin|vap|snus|pouch|harm|smok|alternativ|cigar|fumo|excise|tax|accis', re.I)
def sig(r):
    if r['cat'] == 'PROXY':
        return 'PROXY_TOB' if TOBTOPIC.search(str(r.title)) or re.search(r'Vapers|pouch|Nicotine|Smoke Free Sweden|Addiction', str(r.att), re.I) else 'PROXY_OTHER'
    return r['cat']
m['signal'] = m.apply(sig, axis=1)
m = m[m.signal != 'MULTI']
m['role_factor'] = m.cap.str.contains('apporteur', na=False).map({True: 0.5, False: 1.0})
m['current_term'] = m.date >= '2024-07-16'
m['source'] = 'EP declared meetings register'
m['link'] = m.id.map(lambda i: f'https://www.europarl.europa.eu/meps/en/{i}')
qa = pd.read_csv('raw/question_authors.csv'); qt = pd.read_csv('raw/questions.tsv', sep='\t')
qa = qa.merge(qt[['ref','title']], on='ref')
def qlink(ref):
    typ, rest = ref.split('-'); num, yr = rest.split('/'); return f'https://www.europarl.europa.eu/doceo/document/{typ}-10-{yr}-{num}_EN.html'
qe = pd.DataFrame({'id': qa.id.astype(int), 'date': qa.ref.str[-4:], 'signal': qa.stance.map({'IF':'Q_INDUSTRY','HF':'Q_HEALTH','N':'Q_NEUTRAL'}),
                   'cap': 'Author', 'att': '', 'title': qa.ref + ' – ' + qa.title, 'role_factor': 1.0, 'current_term': True,
                   'source': 'EP written/oral questions (10th term)', 'link': qa.ref.map(qlink)})
sp = pd.read_csv('raw/speeches_classified.csv')
se = pd.DataFrame({'id': sp.id.astype(int), 'date': sp.date, 'signal': 'SPEECH_' + sp.stance, 'cap': 'Speaker', 'att': '',
                   'title': sp.debate + ' – ' + sp.summary, 'role_factor': 1.0, 'current_term': sp.date >= '2024-07-16',
                   'source': 'EP plenary verbatim report (CRE)', 'link': 'https://www.europarl.europa.eu/doceo/document/' + sp.cre + '_EN.html'})
tp = pd.read_csv('raw/trade_press_hits.csv', keep_default_na=False)
pe = pd.DataFrame({'id': tp.id.astype(int), 'date': tp.date, 'signal': tp.signal, 'cap': tp.capacity, 'att': tp.outlet,
                   'title': tp.title + ' – ' + tp.what, 'role_factor': tp.factor.astype(float), 'current_term': tp.current_term.astype(str) == 'True',
                   'source': 'Trade press / conference agenda (' + tp.found_by + ')', 'link': tp.url})
ti = pd.read_csv('raw/tobacco_intelligence_index.csv')
TI = ti[ti.current_term].groupby('id').size().to_dict()
ev = pd.concat([m[['id','date','signal','cap','att','title','role_factor','current_term','source','link']], qe, se, pe], ignore_index=True)
ev = ev[ev.id.isin(S.id)].copy()
ev = ev.merge(S[['id','name','country','group']], on='id', how='left').sort_values(['country','name','date'])
SIGNAME = {'IND':'Tobacco company','TRADE':'Tobacco/nicotine trade association','RETAIL':'Tobacco retailers association','PROXY_TOB':'Front/"harm reduction" group – tobacco topic',
           'PROXY_OTHER':'Front/consumer group – other topic','CONSULT':'Lobbying firm with tobacco client','Q_INDUSTRY':'Question with industry framing','Q_HEALTH':'Question with health framing',
           'Q_NEUTRAL':'Question – neutral/other','HEALTH':'Health / tobacco-control group',
           'SPEECH_IF':'Plenary speech – industry line','SPEECH_HF':'Plenary speech – health line','SPEECH_TAX':'Plenary speech – against EU tobacco tax/own resource',
           'SPEECH_GROW':'Plenary speech – tobacco growers/agriculture','SPEECH_MIXED':'Plenary speech – mixed (logged, not scored)',
           'EVENT_IND':'Speaker at industry-sponsored conference','PRESS_IF':'Press: quoted/interview/op-ed backing industry line','PRESS_HF':'Press: quoted backing the health line','PRESS_N':'Press: neutral mention (logged, not scored)'}

# votes
VOTES = [('TED_withdraw_call','Tobacco tax: "general arrangements" opinion (17 Jun 2026, adopted 325–304)'),
         ('TED_rates_report','Tobacco tax: "structure and rates" text (17 Jun 2026, rejected 181–439)'),
         ('SmokeFree_final','Smoke- and aerosol-free environments resolution (28 Nov 2024, rejected 152–378)')]

wb = Workbook()
F = 'Arial'; hdr = Font(name=F, bold=True, color='FFFFFF'); hfill = PatternFill('solid', fgColor='1D1C22')
blue = Font(name=F, color='0000FF'); base = Font(name=F); bold = Font(name=F, bold=True)
wrap = Alignment(wrap_text=True, vertical='top')
def style_header(ws, row=1):
    for c in ws[row]: c.font = hdr; c.fill = hfill; c.alignment = Alignment(wrap_text=True, vertical='center')

# ---- About
ab = wb.active; ab.title = 'About'
about = [
 ('EU MEPs and the tobacco industry – pilot screen', None),
 ('Built', '14 Oct 2026'),
 ('Scope', '374 MEPs from SE, CZ, DE, PL, IT, RO, HU, GR, PT, ES, FR, LT who are members or substitutes of SANT, INTA, SEDE, ENVI, AGRI, LIBE or ECON (current memberships, EP open data API, 14 Oct 2026). Subcommittee on Tax Matters (FISC) shown for context.'),
 ('What the score measures', 'Documented contact with and public advocacy for the tobacco/nicotine industry in the current term (since 16 Jul 2024). It is a screening signal, not proof of influence or wrongdoing.'),
 ('Signals', 'Meetings declared by MEPs (companies, trade associations, retailer associations, front/"harm reduction" groups, lobbying firms with verified tobacco clients); speaking slots at industry-sponsored conferences (World Nicotine Congress 2026, GTNF 2024); written/oral questions and plenary speeches using industry framing; trade-press quotes, interviews and op-eds backing the industry line. Health-side questions, speeches and meetings with health groups count against the score. Weights are on the Weights sheet and can be changed; scores update automatically.'),
 ('Role adjustment', 'Meetings and press interviews given as rapporteur or shadow rapporteur on a tobacco file count half (Weights sheet, ROLE), because that contact is part of the job. Press coverage of a conference talk already counted has count factor 0.'),
 ('Speeches', '85 plenary speeches since Jul 2024 mention tobacco/nicotine terms; the 35 by MEPs from the 12 countries were read and classified (industry line, health line, anti-tax, growers, mixed). One row per MEP per debate.'),
 ('Trade press', 'Name-by-name searches in 17 outlets: tobacco, vaping and retail trade press in all 12 countries except Lithuania (no searchable outlet), six international outlets for all 374 MEPs, a reverse scan of EU Reporter, plus conference agendas. Every hit was read and classified by hand. Items from before 16 Jul 2024 are listed in "Earlier record (not scored)". Full method: 6_trade_archives/METHODOLOGY.md.'),
 ('National context', 'Several countries have large tobacco growing/manufacturing or (Sweden) snus interests. A high score in those countries can reflect constituency interest. Compare MEPs within the same country.'),
 ('Votes', 'Three plenary votes are shown for context only and are NOT scored: on 17 Jun 2026 both tobacco-tax texts split groups for opposite reasons (health side vs anti-tax side), so a vote alone does not show direction.'),
 ('Sources', 'EP open data API (MEPs, committees); EP declared-meetings register (CSV export, searched by 90+ organisation and topic terms in 9 languages); EU Transparency Register (client lists of lobbying firms); EP parliamentary questions search (10th term, full text); EP plenary debates search and verbatim reports (CRE); trade-press archives and conference agendas (see 6_trade_archives); Tobacco Tactics (conference sponsors); HowTheyVote.eu roll-call data (export of 10 Oct 2026, CC BY 4.0).'),
 ('Not covered yet', 'Paywalled trade intelligence (Tobacco Intelligence is listed as an unverified index only; ECigIntelligence closed); events hosted in Parliament; party-conference sponsorship. See the "Checked" sheet for what was searched without results.'),
 ('Caveats', 'About 90 MEPs publish few or no meetings, so a low score can mean non-disclosure. Meeting titles are free text; organisation classification was done by hand (see Entities). Front-group funding links are not verified in this file – check each before citing.'),
]
for i, (k, v) in enumerate(about, 1):
    ab.cell(i, 1, k).font = Font(name=F, bold=True, size=14 if i == 1 else 10)
    if v: c = ab.cell(i, 2, v); c.font = base; c.alignment = wrap
ab.column_dimensions['A'].width = 24; ab.column_dimensions['B'].width = 120

# ---- Weights
wt = wb.create_sheet('Weights')
wt.append(['Signal', 'Code', 'Weight per item', 'Why'])
WEIGHTS = [('Meeting: tobacco company','IND',1,'Direct contact'),
           ('Meeting: tobacco/nicotine trade association','TRADE',1,'Direct contact via sector body'),
           ('Meeting: tobacco retailers association','RETAIL',2,'Closest equivalent to the Japanese retailers trail'),
           ('Meeting: front/"harm reduction" group on tobacco topic','PROXY_TOB',1.5,'Non-obvious channel'),
           ('Meeting: front/consumer group on another topic','PROXY_OTHER',0.5,'Weak – group also works on other files'),
           ('Meeting: lobbying firm with verified tobacco client','CONSULT',2,'Non-obvious channel; client verified in Transparency Register'),
           ('Speaker at industry-sponsored conference (World Nicotine Congress, GTNF)','EVENT_IND',3,'The closest EU equivalent to a caucus list: public stage paid for by BAT, JTI, Imperial, PMI'),
           ('Question with industry framing','Q_INDUSTRY',3,'Public advocacy on the record'),
           ('Plenary speech – industry line (harm reduction, against bans/taxes)','SPEECH_IF',2,'Public advocacy on the record'),
           ('Plenary speech – tobacco growers/agriculture','SPEECH_GROW',0.5,'Weak – tobacco named among several crops'),
           ('Plenary speech – against EU tobacco tax as own resource','SPEECH_TAX',0.5,'Weak – mostly a budget/sovereignty argument'),
           ('Press: quoted, interviewed or op-ed backing the industry line','PRESS_IF',1,'Trade/consumer press (general press if found); coverage of an item already counted has factor 0'),
           ('Question with health framing','Q_HEALTH',-3,'Public advocacy for tobacco control'),
           ('Plenary speech – health line','SPEECH_HF',-2,'Public advocacy for tobacco control'),
           ('Press: quoted backing the health line','PRESS_HF',-1,'Counterweight to PRESS_IF'),
           ('Meeting: health / tobacco-control group','HEALTH',-1,'Counterweight'),
           ('Rapporteur / shadow factor (meetings, press)','ROLE',0.5,'Count factor for meetings and interviews in that capacity (set in Evidence column L)')]
for w in WEIGHTS: wt.append(list(w))
for r in range(2, len(WEIGHTS) + 2): wt.cell(r, 3).font = blue
wt.append([]); wt.append(['Tier thresholds', '', '', ''])
TIERS = [('Strong signals (score ≥)', 'T_STRONG', 8), ('Moderate (score ≥)', 'T_MOD', 4), ('Contact (score >)', 'T_CONTACT', 0), ('Health side (score ≤)', 'T_HEALTH', -1)]
t0 = wt.max_row + 1
for t in TIERS: wt.append([t[0], t[1], t[2], '']); wt.cell(wt.max_row, 3).font = blue
style_header(wt)
for col, w in zip('ABCD', [52, 14, 16, 60]): wt.column_dimensions[col].width = w
WROW = {code: i + 2 for i, (_, code, _, _) in enumerate(WEIGHTS)}
TROW = {code: t0 + i for i, (_, code, _) in enumerate(TIERS)}

# ---- Evidence
es = wb.create_sheet('Evidence')
ecols = ['MEP id','MEP','Country','Group','Date','Signal code','Signal','Capacity','Organisation / outlet','Topic / question / headline','Current term','Count factor','Source','Link']
es.append(ecols)
for _, r in ev.iterrows():
    es.append([int(r.id), r['name'], r.country, r.group, r.date, r.signal, SIGNAME.get(r.signal, r.signal), r.cap, r.att, r.title,
               'yes' if r.current_term else 'no', r.role_factor, r.source, r.link])
style_header(es)
for col, w in zip('ABCDEFGHIJKLMN', [9, 26, 11, 10, 11, 12, 34, 16, 40, 60, 8, 8, 28, 50]): es.column_dimensions[get_column_letter(ord(col) - 64)].width = w
NE = es.max_row
es.auto_filter.ref = f'A1:N{NE}'; es.freeze_panes = 'C2'
for row in es.iter_rows(min_row=2):
    for c in row: c.font = base
    if row[11].value == 0.5: row[11].value = f'=Weights!$C${WROW["ROLE"]}'
    if row[13].value: row[13].hyperlink = row[13].value; row[13].font = Font(name=F, color='0563C1', underline='single')

# ---- earlier record (press before the current term) – text only, not scored
old = tp[tp.current_term.astype(str) != 'True']
old = old[old.factor.astype(float) > 0]
EARLIER = old.sort_values('date').groupby('id').apply(lambda g: '; '.join(f"{o} {str(d)[:4]}: {w[:90]}" for o, d, w in zip(g.outlet, g.date, g.what))).to_dict()

# ---- MEPs
ms = wb.create_sheet('MEPs', 1)
codes = ['IND','TRADE','RETAIL','PROXY_TOB','PROXY_OTHER','CONSULT','EVENT_IND','Q_INDUSTRY','SPEECH_IF','SPEECH_GROW','SPEECH_TAX','PRESS_IF','Q_HEALTH','SPEECH_HF','PRESS_HF','HEALTH']
cols = ['MEP id','MEP','Country','Group','Committees (7 in scope)','FISC','Tier','Score','Rank in country'] + \
       ['Tobacco co. meetings','Trade assoc. meetings','Retailer meetings','Front group (tobacco)','Front group (other)','Lobby-firm meetings','Industry-event speaker',
        'Industry-framed questions','Industry-line speeches','Grower speeches','Anti-tax speeches','Pro-industry press','Health-framed questions','Health-line speeches','Health-line press','Health-group meetings'] + \
       ['Distinct industry orgs met','Earlier record (not scored)','Tobacco Intelligence mentions since Jul 2024 (paywalled, unverified, not scored)'] + [v[1] for v in VOTES] + ['Reviewer note','National context','Facebook','X / Twitter','Profile']
ms.append(cols)
orgs = m[m.current_term & m.signal.isin(['IND','TRADE','RETAIL','PROXY_TOB','CONSULT'])].groupby('id').att.apply(lambda s: len({re.sub(r'[^a-z]','', x.split('/')[0].lower())[:14] for x in s}))
S = S.sort_values(['country','last_name'])
n = len(S)
for i, (_, r) in enumerate(S.iterrows(), start=2):
    row = [int(r.id), r['name'], r.country, r.group, r.committees, r.fisc, None, None, None]
    for k, code in enumerate(codes):
        col_letter = get_column_letter(10 + k)
        row.append(f'=SUMIFS(Evidence!$L$2:$L${NE},Evidence!$A$2:$A${NE},$A{i},Evidence!$F$2:$F${NE},"{code}",Evidence!$K$2:$K${NE},"yes")')
    row.append(int(orgs.get(r.id, 0)))
    row.append(EARLIER.get(r.id, ''))
    row.append(int(TI.get(r.id, 0)))
    for v in VOTES:
        val = r.get(v[0]); row.append({'FOR':'for','AGAINST':'against','ABSTENTION':'abstained','DID_NOT_VOTE':'did not vote'}.get(val, '') if isinstance(val, str) else '')
    row += [r.note, r.national_context, r.facebook if isinstance(r.facebook, str) else '', r.twitter if isinstance(r.twitter, str) else '', f'https://www.europarl.europa.eu/meps/en/{int(r.id)}']
    ms.append(row)
    # score = sum count_k * weight_k
    terms = '+'.join(f'{get_column_letter(10 + k)}{i}*Weights!$C${WROW[code]}' for k, code in enumerate(codes))
    ms.cell(i, 8, f'=ROUND({terms},1)')
    ms.cell(i, 7, f'=IF(H{i}>=Weights!$C${TROW["T_STRONG"]},"Strong signals",IF(H{i}>=Weights!$C${TROW["T_MOD"]},"Moderate",IF(H{i}>Weights!$C${TROW["T_CONTACT"]},"Contact",IF(H{i}<=Weights!$C${TROW["T_HEALTH"]},"Health side","No signal"))))')
    ms.cell(i, 9, f'=COUNTIFS($C$2:$C${n+1},C{i},$H$2:$H${n+1},">"&H{i})+1')
style_header(ms)
widths = [9, 26, 11, 10, 40, 11, 15, 8, 9] + [11] * len(codes) + [11, 40, 14, 18, 18, 18, 60, 45, 30, 30, 36]
for k, w in enumerate(widths, 1): ms.column_dimensions[get_column_letter(k)].width = w
ms.row_dimensions[1].height = 48
for row in ms.iter_rows(min_row=2):
    for c in row: c.font = base
    row[10 + len(codes)].alignment = wrap
    for c in (row[-3], row[-2], row[-1]):
        if c.value: c.hyperlink = c.value; c.font = Font(name=F, color='0563C1', underline='single')
last = get_column_letter(len(cols))
ms.auto_filter.ref = f'A1:{last}{n+1}'; ms.freeze_panes = 'C2'
ms.conditional_formatting.add(f'G2:G{n+1}', FormulaRule(formula=[f'G2="Strong signals"'], fill=PatternFill('solid', fgColor='F4C7C3')))
ms.conditional_formatting.add(f'G2:G{n+1}', FormulaRule(formula=[f'G2="Moderate"'], fill=PatternFill('solid', fgColor='FCE8B2')))
ms.conditional_formatting.add(f'G2:G{n+1}', FormulaRule(formula=[f'G2="Health side"'], fill=PatternFill('solid', fgColor='C9E7F5')))

# ---- Questions (all authors, incl. out of scope)
qs = wb.create_sheet('Questions')
qs.append(['Reference','Framing','Title','Authors','Any author in scope?','Link'])
qa_all = pd.read_csv('raw/question_authors.csv')
for _, r in qt.iterrows():
    ids = qa_all[qa_all.ref == r.ref].id.astype(int).tolist()
    qs.append([r.ref, {'IF':'Industry','HF':'Health','N':'Neutral/other'}[r.stance], r.title, r.authors.replace(';', ', '), 'yes' if any(i in set(S.id) for i in ids) else 'no', qlink(r.ref)])
style_header(qs)
for col, w in zip('ABCDEF', [14, 12, 70, 60, 10, 55]): qs.column_dimensions[col].width = w
for row in qs.iter_rows(min_row=2):
    for c in row: c.font = base
    row[5].hyperlink = row[5].value; row[5].font = Font(name=F, color='0563C1', underline='single')
qs.auto_filter.ref = f'A1:F{qs.max_row}'; qs.freeze_panes = 'A2'

# ---- Entities
en = wb.create_sheet('Entities')
en.append(['Organisation','Type (code)','Evidence of tobacco link used here','Register ID'])
ENT = [
 ('Philip Morris International / Tabaqueira (PT) / Papastratos (GR) / PM national affiliates','IND','Tobacco manufacturer (PMI subsidiaries)','51925911965-76'),
 ('British American Tobacco (incl. national affiliates)','IND','Tobacco manufacturer','2427500988-58'),
 ('Japan Tobacco International (JTI, JT International, JTI Hellas/Italia)','IND','Tobacco manufacturer','71175716023-03'),
 ('Imperial Brands / Altadis / SEITA','IND','Tobacco manufacturer','62460931291-40'),
 ('Swedish Match / Skruf Snus / Haypp','IND','Snus and nicotine-pouch makers; online pouch retailer','56705163713-93'),
 ('Manifatture Sigaro Toscano; Karelia Tobacco; Fábrica de Tabaco Micaelense; Logista','IND','Cigar/cigarette makers; tobacco distributor',''),
 ('Tobacco Europe (former CECCM)','IND','Association of the major cigarette makers','1496873833-97'),
 ('European Cigar Manufacturers Association (ECMA); Bundesverband der Zigarrenindustrie; ANFIC; ACIT','TRADE','Cigar/tobacco manufacturers associations','92802501097-37'),
 ('European Smoking Tobacco Association (ESTA); BVTE; Tobaksleverantörsföreningen; Mesa del Tabaco','TRADE','Tobacco sector associations','0138855852-93'),
 ('Nordic Nicotine Pouches Alliance; NordicPouch; Independent European Vape Alliance (IEVA); France Vapotage; Bündnis für Tabakfreien Genuss','TRADE','Nicotine pouch / vape trade associations','432272548963-49; 132577234842-10'),
 ('Federazione Italiana Tabaccai; Confédération des buralistes; Unión de Asociaciones de Estanqueros','RETAIL','National tobacco retailers associations','78764438624-42; 792847423808-38'),
 ('World Vapers\' Alliance; Consumer Choice Center (Europe); Taxpayers Association of Europe; We Are Innovation; Considerate Pouches; Smoke Free Sweden; Institute for Rational Addiction Policies; GINN (with ex-MEP Nissinen)','PROXY','Advocacy for vaping/snus/"harm reduction" or against tobacco taxes. Funding links NOT verified in this file – check (e.g. Tobacco Tactics) before citing. IRAP was also met by health-side MEPs.',''),
 ('MUST & Partners','CONSULT','Transparency Register: client Philip Morris International Inc., €100,000–199,999, files TPD, TED, smoke-free recommendation','080551814378-33'),
 ('EUPPORTUNITY (QB, Lda.)','CONSULT','Transparency Register: client Tabaqueira II (PMI), €50,000–99,999, "tobacco related"','38225546532-14'),
 ('Forward Global','CONSULT','Transparency Register: client Independent European Vape Alliance, €100,000–199,999, health & taxation','54210841652-13'),
 ('Haizum Strategic Government Affairs; B&K Agency; Utopia Lab; Aretera PA','CONSULT/other','Appeared in the same declared meeting as BAT, PMI, ECMA or Considerate Pouches; clients not checked',''),
 ('World Nicotine Congress (WNC Global Ltd), Brussels 23–25 Mar 2026','EVENT','Sponsored by BAT (as OMNI), JTI and Imperial Brands; founded by the GTNF founder (Tobacco Tactics)',''),
 ('Global Tobacco & Nicotine Forum (GTNF), Athens 2024 / Brussels 2025','EVENT','Run by the Tobacco Merchants Association (now Nicotine Resource Consortium); tobacco-company sponsors since 2008, 2025 list incl. PMI, BAT, JTI, Imperial, Altria (Tobacco Tactics)',''),
 ('Vejpkollen; Vaping Post; Le Monde du Tabac; Deutsche Tabak-Zeitung; Tobacco Reporter; Tabaccai.it; 2Firsts; Filter; EU Reporter; Wiadomości Handlowe; Zboží & Prodej; Trade magazin; Distribuição Hoje; Financial Intelligence; Agronews (GR); Agronews Castilla y León','PRESS','Sector, retail, agricultural and nicotine-consumer press searched by MEP name (full list in 6_trade_archives/sources_searched.csv). Ownership/funding not checked – being quoted there is public advocacy, not proof of payment. EU Reporter carries sponsored and unsolicited articles',''),
 ('Tobacco Intelligence','INDEX','Paywalled industry intelligence service; its own search index was queried for each MEP. Context unreadable, so mentions are counted in a separate column and not scored',''),
 ('Kangaroo Group','EVENT (earlier)','Cross-party MEP forum that hosted harm-reduction events in 2020–21 (EU Reporter); funding not checked',''),
 ('Smoke Free Partnership; Contre-feu; Association of European Cancer Leagues; national cancer societies; ESC; ECDA; Lung Cancer Europe','HEALTH','Tobacco-control / health organisations (counterweight)',''),
]
for e in ENT: en.append(list(e))
style_header(en)
for col, w in zip('ABCD', [70, 14, 80, 30]): en.column_dimensions[col].width = w
for row in en.iter_rows(min_row=2):
    for c in row: c.font = base; c.alignment = wrap

# ---- Checked
ck = wb.create_sheet('Checked')
ck.append(['Angle','What was searched','Result'])
CK = [
 ('KPMG illicit-trade figures (PMI-commissioned)','Full text of all 10th-term questions for "KPMG"; sponsored articles and report launches in Brussels','No MEP question cites KPMG; PMI launch events/partner articles name no MEPs'),
 ('Industry trade fair stage','InterTabac 2025/2026 conference programmes (Dortmund)','No MEP speakers listed'),
 ('Awards','World Vapers\' Alliance "Champions" (Jul 2025); Taxpayers Association of Europe; Taxpayers Protection Alliance "Profile in Courage"','No in-scope MEPs found (TPA award went to ex-MEP Johan Nissinen, Oct 2025). One TAE "Awards ceremony" meeting (Moritz Körner) is in Evidence'),
 ('Negative control','MEPs Against Cancer membership 2024–2029','Leaflet does not list members; list must be requested from ECL'),
 ('Retailer pledges','French buralistes white paper for the 2024 European election','No candidate list published'),
 ('Watchdog monitoring','TabakNee.nl lobby analyses (Oct 2025, Jul 2026)','Group totals (371 tobacco vs 81 health meetings, Jun 2024–Jun 2026); named MEPs were Dutch (out of scope)'),
 ('National trade press (14–15 Oct)','Name searches for each country\'s in-scope MEPs: Vejpkollen SE, DTZ DE, Tabaccai.it IT, Wiadomości Handlowe PL, Zboží & Prodej CZ, Trade magazin HU, Distribuição Hoje PT, Financial Intelligence RO, Agronews GR, Agronews Castilla y León ES','Hits in Evidence (PRESS_*). No tobacco hits in DE (current term), IT, PL, CZ, HU, PT, GR, ES; RO only 2 neutral (Negrescu). No searchable Lithuanian trade outlet found'),
 ('International trade press (15 Oct)','All 374 in-scope MEPs by quoted full name: Le Monde du Tabac, Vaping Post, Tobacco Reporter, 2Firsts, Filter; EU Reporter by reverse scan of 405 tobacco/nicotine articles','Hits in Evidence; 13 false matches rejected (6_trade_archives/rejected_matches.csv)'),
 ('Paywalled / closed sources','Tobacco Intelligence (index only), ECigIntelligence (index closed), Sigmagazine IT (age gate)','Tobacco Intelligence: 61 index matches for 24 MEPs, counted in a separate column, not scored'),
 ('Industry conferences','World Nicotine Congress Brussels 2026 agenda; GTNF 2024 (Athens) and 2025 (Brussels) speaker lists; Global Forum on Nicotine 2025 and 2026 (Warsaw) programmes','WNC 2026: Fiocchi, Falcone, Weimers, Timgren. GTNF 2024: Fiocchi. GTNF 2025 and GFN 2025/2026: no MEP speakers'),
 ('Plenary speeches','EP debates search (10th term) for 13 keywords in 5 languages → 97 agenda items; verbatim reports parsed speech by speech with a strict multilingual tobacco regex','85 matching speeches (all MEPs); 35 by MEPs from the 12 countries classified – see Evidence (SPEECH_*) and 5_speeches'),
 ('Lobbying-firm client lists','Transparency Register profiles of firms seen in meetings','3 firms confirmed with tobacco/vape clients (Entities sheet); register cannot be searched by client'),
]
for c in CK: ck.append(list(c))
style_header(ck)
for col, w in zip('ABC', [38, 70, 80]): ck.column_dimensions[col].width = w
for row in ck.iter_rows(min_row=2):
    for c in row: c.font = base; c.alignment = wrap

wb.save('out/EU_MEPs_tobacco_screen.xlsx')
print('rows MEPs', n, 'evidence', NE - 1)
