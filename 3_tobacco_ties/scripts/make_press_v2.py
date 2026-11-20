"""v2 trade-press assembly (15 Oct 2026).
Builds raw/trade_press_hits.csv (scored + logged items), raw/trade_press_rejected.csv (false matches),
raw/trade_sources_searched.csv and raw/tobacco_intelligence_index.csv from the reviewed scan files in raw/scan_v2/.
"""
import json, pandas as pd

SV = 'raw/scan_v2/'
TERM_START = '2024-07-16'
OUTLET = {
 'vejpkollen.se': ('Vejpkollen', 'SE', 'Nicotine-consumer news site'),
 'vapingpost.com': ('Vaping Post', 'intl', 'Vaping trade/consumer news'),
 'lemondedutabac.com': ('Le Monde du Tabac', 'FR', "Tobacconists' trade magazine"),
 'tobaccoreporter.com': ('Tobacco Reporter', 'intl', 'Tobacco trade magazine'),
 '2firsts.com': ('2Firsts', 'intl', 'Vape/nicotine industry news'),
 'filtermag.org': ('Filter', 'intl', 'Harm-reduction news site'),
 'eureporter.co': ('EU Reporter', 'intl', 'EU affairs site that carries sponsored and unsolicited articles'),
 'financialintelligence.ro': ('Financial Intelligence', 'RO', 'Business news'),
 'agronewscastillayleon.com': ('Agronews Castilla y León', 'ES', 'Agricultural press'),
 'euronews.com': ('Euronews', 'intl', 'General press (found incidentally)'),
 'eunews.it': ('Eunews', 'intl', 'General EU press (found incidentally)'),
 'wnc.global': ('World Nicotine Congress 2026 agenda', 'BE', 'Industry-sponsored conference'),
 'tobaccotactics.org': ('GTNF 2024 speaker list (via Tobacco Tactics)', 'GR', 'Industry-sponsored conference'),
}
def outlet_of(u):
    for k in OUTLET:
        if k in u: return k
    return ''

rows = []
def add(id, date, url, title, what, cls, capacity='', factor=None, note='', found_by=''):
    rows.append(dict(id=id, date=date, url=url, title=title, what=what, cls=cls, capacity=capacity, factor=factor, note=note, found_by=found_by))

# ---------- 1. Conference agendas (14 Oct) ----------
WNC = 'https://www.wnc.global/wnc-brussels-2026/agenda'
for id, cap, t in [(197607, 'Keynote speaker', 'WNC Brussels 2026 agenda – Keynote, 24 Mar 2026 11:30–11:45'),
                   (257137, 'Keynote speaker', 'WNC Brussels 2026 agenda – Keynote, 24 Mar 2026 12:55–13:15'),
                   (123562, 'Keynote speaker', 'WNC Brussels 2026 agenda – Keynote, 24 Mar 2026 14:30–14:50'),
                   (257090, 'Panel speaker', 'WNC Brussels 2026 agenda – panel "Reimagining Impact: Sustainability Narratives in Tobacco", 24 Mar 2026')]:
    add(id, '2026-03-24', WNC, t, 'Speaker at the World Nicotine Congress (sponsors incl. BAT, JTI, Imperial Brands)', 'EVENT_IND', cap, found_by='Agenda read in full')
add(197607, '2024-09-25', 'https://www.tobaccotactics.org/article/global-tobacco-and-nicotine-forum-2024/', 'Global Tobacco & Nicotine Forum 2024 (Athens, 24–26 Sep) – speaker list',
    'Listed among GTNF 2024 speakers', 'EVENT_IND', 'Speaker', note='Session date not published; mid-conference date used', found_by='Tobacco Tactics speaker list')

# ---------- 2. Vejpkollen (14 Oct, verified by reading each article) ----------
VK = 'https://www.vejpkollen.se/'
J25 = (VK + '2025/07/politiker-reagerar-pa-nikotinskatter-eu-saboterar-svensk-tobakspolitik/', 'Politiker reagerar på nikotinskatter – "EU saboterar svensk tobakspolitik"')
O26 = (VK + '2026/10/svenska-politiker-kritiserar-nikotinkrav-och-regeringen-sager-nej-till-storre-eu-budget/', 'Svenska politiker kritiserar nikotinkrav – och regeringen säger nej till större EU-budget')
fb = 'On-site search for the full name (14 Oct)'
add(123562, '2025-07-31', *J25, 'Sweden should reject the whole tobacco-tax proposal while the snus tax remains', 'PRESS_IF', 'Quoted', found_by=fb)
add(197404, '2025-07-31', *J25, 'The Commission should withdraw the proposal; the snus tax unfairly burdens Swedish snus users', 'PRESS_IF', 'Quoted', found_by=fb)
add(123562, '2025-09-10', VK + '2025/09/weimers-allians-mellan-snusare-och-vejpare-kan-radda-rokfria-alternativ/', 'Weimers: Allians mellan snusare och vejpare kan rädda rökfria alternativ i EU',
    'Interview: calls for alliances to defend pouches and vapes against EU taxes and restrictions', 'PRESS_IF', 'Interviewed', found_by=fb)
add(123562, '2026-04-01', VK + '2026/04/weimers-nolltolerans-mot-nikotin-ar-domt-att-misslyckas/', 'Weimers: "Nolltolerans mot nikotin är skadligt – dömt att misslyckas"',
    'Report of his WNC keynote; urges the nicotine industry to be more active in the debate', 'PRESS_IF', 'Event report', factor=0, note='Coverage of the WNC keynote already counted', found_by=fb)
add(197404, '2026-09-21', VK + '2026/09/eu-parlamentet-vill-skilja-pa-riskerna-med-olika-nikotinprodukter-men-oppnar-samtidigt-for-smakforbud/',
    'EU-parlamentet vill skilja på riskerna med olika nikotinprodukter – men öppnar samtidigt för smakförbud',
    'Says she pushed (as SANT negotiator) for the cardiovascular report to recognise different risks of nicotine products', 'PRESS_IF', 'Quoted', found_by=fb)
add(197404, '2026-10-12', *O26, "Health ministers' letter starts from the wrong premise; expects the Commission to consider the Swedish model", 'PRESS_IF', 'Quoted', found_by=fb)
add(123562, '2026-10-12', *O26, "A pouch ban would reverse Sweden's gains from switching away from cigarettes", 'PRESS_IF', 'Quoted', found_by=fb)
add(257089, '2026-10-12', *O26, "Snus is a key reason for Sweden's low smoking; EU bans are the wrong direction", 'PRESS_IF', 'Quoted', found_by=fb)
add(2268, '2026-10-12', *O26, 'Snus policy should be decided nationally (no product position)', 'PRESS_N', 'Quoted', found_by=fb)
add(38542, '2026-10-12', *O26, 'Banning white snus while other products stay on sale is absurd (out of scope: no seat on the 7 committees)', 'PRESS_IF', 'Quoted', found_by=fb)
add(123562, '2023-10-09', VK + '2023/10/hemlig-rapport-eu-vill-forbjuda-vitt-snus-aven-i-sverige/', 'Varningen: "EU vill förbjuda vitt snus – även i Sverige"',
    'Snus exemption does not cover pouches, so a ban would apply in Sweden too', 'PRESS_IF', 'Quoted', found_by=fb)
add(123562, '2024-01-11', VK + '2024/01/risk-for-eu-forbud-mot-vitt-snus-raknar-med-forslag-redan-i-var/', 'De kämpar för skademinimering i EU – "Risk för förbud mot nikotinpåsar i vår"',
    'Named as a vocal harm-reduction advocate (with Johan Nissinen, Sara Skytterdal)', 'PRESS_IF', 'Mentioned', found_by=fb)

# ---------- 3. General press found incidentally (14 Oct) ----------
add(261038, '2026-08-20', 'https://www.euronews.com/my-europe/2026/08/20/hundreds-of-meetings-8-million-a-year-how-big-tobacco-lobbies-the-eu',
    'Hundreds of meetings, €8 million a year: How Big Tobacco lobbies the EU', 'As TED rapporteur: higher taxes will not stop smoking, would cut revenue and boost illicit trade',
    'PRESS_IF', 'Interviewed', factor=0.5, note='Rapporteur capacity – half weight', found_by='Web search')
add(257137, '2026-04-08', 'https://www.eunews.it/en/2026/04/08/lets-not-penalise-excellence-mep-falcone-believes-excessive-taxation-of-tobacco-can-be-counterproductive/',
    '"Let\'s not penalise excellence": MEP Falcone believes excessive taxation of tobacco can be counterproductive',
    'As EPP lead on the tobacco-tax file: excessive taxes feed the black market; sector is an industrial pillar', 'PRESS_IF', 'Interviewed', factor=0.5,
    note='Shadow-rapporteur capacity – half weight', found_by='Web search')

# ---------- 4. Reviewed scan files (15 Oct) ----------
def load(fn, found_by, factor_overrides=None):
    d = json.load(open(SV + fn))
    for it in d['items']:
        add(it['id'], it.get('date', ''), it['u'], it['t'], it.get('what', ''), it['cls'], it.get('cap', ''), factor=it.get('factor'),
            note=it.get('note', ''), found_by=found_by)
load('lemondedutabac_reviewed.json', 'WordPress search, quoted full name (all 374)')
load('tobaccoreporter_reviewed.json', 'WordPress search, quoted full name (all 374)')
load('2firsts_reviewed.json', 'Site search, quoted full name (all 374)')
load('vapingpost_reviewed.json', 'WordPress search, quoted full name (all 374)')
load('filtermag_reviewed.json', 'WordPress search, quoted full name (all 374)')
load('eureporter_reviewed.json', 'Reverse scan: all EU Reporter articles matching tobacco/nicotine/vaping/snus/e-cigarette/smoke-free, checked for all 374 names')
nd = json.load(open(SV + 'national_done.json'))
for site, v in nd.items():
    for it in v.get('items', []):
        add(it['id'], it['date'], it['u'], it['t'], it['what'], it['cls'], found_by='WordPress search, surname + tobacco stem')
if __import__('os').path.exists(SV + 'agronews_cyl_reviewed.json'):
    load('agronews_cyl_reviewed.json', 'WordPress search, surname + tobacco stem')

df = pd.DataFrame(rows)
df['outlet_key'] = df.url.map(outlet_of)
df['outlet'] = df.outlet_key.map(lambda k: OUTLET.get(k, ('', '', ''))[0])
df['outlet_country'] = df.outlet_key.map(lambda k: OUTLET.get(k, ('', '', ''))[1])
df['outlet_type'] = df.outlet_key.map(lambda k: OUTLET.get(k, ('', '', ''))[2])
# DUP → same signal as the item it repeats, count factor 0
df.loc[df.cls == 'DUP', 'note'] = df.loc[df.cls == 'DUP', 'note'].where(df.loc[df.cls == 'DUP', 'note'] != '', 'Repeats an item already counted')
df.loc[df.cls == 'DUP', 'factor'] = 0
df.loc[df.cls == 'DUP', 'cls'] = 'PRESS_IF'
rej = df[df.cls == 'FP'].copy()
df = df[df.cls != 'FP'].copy()
df['signal'] = df.cls
df['factor'] = df.factor.where(df.factor.notna(), 1)
df['current_term'] = df.date.fillna('').str[:10].ge(TERM_START) & df.date.fillna('').str.len().ge(7)
m = pd.read_pickle('meps2.pkl')
m['mep'] = m.first_name + ' ' + m.last_name.str.title()
df = df.merge(m[['id', 'mep', 'country_code', 'group']], on='id', how='left')
df['in_scope'] = df.id.isin(m[m.n7.str.len() > 0].id)
df = df.drop_duplicates(['id', 'url', 'signal'])
cols = ['id', 'mep', 'country_code', 'group', 'in_scope', 'outlet', 'outlet_country', 'outlet_type', 'date', 'current_term', 'signal', 'factor', 'capacity', 'title', 'what', 'url', 'found_by', 'note']
df = df.sort_values(['current_term', 'signal', 'date'], ascending=[False, True, False])[cols]
df.to_csv('raw/trade_press_hits.csv', index=False)
rej.merge(m[['id', 'mep']], on='id', how='left')[['id', 'mep', 'outlet_key', 'date', 'title', 'what', 'url']].to_csv('raw/trade_press_rejected.csv', index=False)
print(df.groupby(['current_term', 'signal']).size())
print('rejected', len(rej))

# ---------- 5. Tobacco Intelligence index (paywalled; not scored) ----------
ti = json.load(open(SV + 'tobaccointelligence_index.json'))
tid = pd.DataFrame(ti['items']).merge(m[['id', 'mep', 'country_code']], on='id', how='left')
tid['current_term'] = tid.date >= TERM_START
tid[['id', 'mep', 'country_code', 'date', 'current_term', 't', 'u']].rename(columns={'t': 'title', 'u': 'url'}).to_csv('raw/tobacco_intelligence_index.csv', index=False)

# ---------- 6. Sources searched (14 + 15 Oct) ----------
nd = json.load(open(SV + 'national_done.json'))
S = [
 # outlet, country, type, how searched, names, queries, articles checked, result, date
 ('Vejpkollen (vejpkollen.se)', 'SE', 'Nicotine-consumer news', 'On-site search, full name; each article read', '16 Swedish in-scope MEPs', '', '', 'Weimers 3+1 repeat, Polfjärd 3, Teodorescu Måwe 1, Sjöstedt 1 neutral; out of scope Danielsson; earlier Weimers 2023–24', '14 Oct'),
 ('Deutsche Tabak-Zeitung (tabakzeitung.de)', 'DE', 'Tobacco trade weekly', 'On-site search, full name', '74 German in-scope MEPs', '74', '', 'No current-term hits; 3 old or incidental mentions (Radtke, Barley, McAllister)', '14 Oct'),
 ('Tabaccai.it (Federazione Italiana Tabaccai)', 'IT', "Tobacconists' federation news", 'Joomla search, exact phrase', '63 Italian in-scope MEPs', '63', '', 'No hits', '14 Oct'),
 ('Le Monde du Tabac (lemondedutabac.com)', 'FR', "Tobacconists' trade magazine", 'WordPress REST search, quoted full name; 68 rate-limited queries retried', 'All 374', '442', '36', 'Current term: Knafo (Jan 2026, + 2 back-references), Moretti and Castillo (Dec 2024, health line). Earlier: Zdechovský 2017–19 (incl. op-ed), Liese, Fiocchi, González Casares, Ripa 2021, Allione 2022, Peltier 2018, Andriukaitis 2013–14, Clergeau 2014/2020, N. Bay 2015, Mariani 2013, C. Bay 2015, Maréchal 2015', '15 Oct'),
 ('Vaping Post (vapingpost.com)', 'intl', 'Vaping trade/consumer news', 'WordPress REST search, quoted full name', 'All 374', '374', '11', "Current term: Polfjärd (May 2025, her op-ed reported). Earlier: Liese (World Vapers' Alliance 2021–22), Fiocchi 2021, Weimers 2023–24, Arłukowicz 2022", '15 Oct'),
 ('Tobacco Reporter (tobaccoreporter.com)', 'intl', 'Tobacco trade magazine', 'WordPress REST search, quoted full name', 'All 374', '374', '6', 'Current term: Fiocchi (GTNF report, repeat), Kubín (neutral). Earlier: Weimers 2023 x2, Moretti 2023', '15 Oct'),
 ('2Firsts (2firsts.com)', 'intl', 'Vape/nicotine industry news', 'Site search, quoted full name; results isolated against a no-result search', 'All 374', '374', '10', 'Current term: González Casares and Wölken (Jan 2026, call for Commission to explain contacts with PMI), Jarubas (neutral). Earlier: Liese 2022–23, Moretti 2022, Veryga 2023', '15 Oct'),
 ('Filter (filtermag.org)', 'intl', 'Harm-reduction news', 'WordPress REST search, quoted full name', 'All 374', '374', '1', 'Current term: Liese (Sep 2024, e-cigarettes as a tool for heavy smokers)', '15 Oct'),
 ('EU Reporter (eureporter.co)', 'intl', 'EU affairs site carrying sponsored/unsolicited articles', 'Reverse scan: all 405 articles matching tobacco/nicotine/vaping/snus/e-cigarette/smoke-free, checked for all 374 names', 'All 374', '6 terms', '405', 'Current term: Polfjärd, Tobé, Castillo (industry line); Falcone x2, Pedullà (tax hearing, half weight); Ferber, Niedermayer, Kubín (neutral). Earlier: Weimers 2023–24, Polfjärd 2023, Gahler 2020–21 (Kangaroo Group harm-reduction events)', '15 Oct'),
 ('Tobacco Intelligence (tobaccointelligence.com)', 'intl', 'Paywalled industry intelligence', "WordPress REST search of the site's own full-text index, quoted full name; articles not readable", 'All 374', '374', '0 (paywall)', '61 index matches for 24 MEPs (see tobacco_intelligence_index.csv); context unverified, not scored', '15 Oct'),
 ('Wiadomości Handlowe (wiadomoscihandlowe.pl)', 'PL', 'Retail trade news (tobacco section)', 'Site search, surname; each article read', '30 Polish in-scope MEPs', '30', '224', 'No tobacco hits (51 name mentions on other topics)', '15 Oct'),
 ('Zboží & Prodej (zboziaprodej.cz)', 'CZ', 'Retail trade news', 'WordPress REST search, surname + tabak / nikotin / cigaret', '19 Czech in-scope MEPs', '57', '27', 'No hits (1 false match rejected)', '15 Oct'),
 ('Trade magazin (trademagazin.hu)', 'HU', 'Retail trade news (covers national tobacco shops)', 'WordPress REST search, surname + dohány / nikotin / cigarett', '12 Hungarian in-scope MEPs', '36', '193', 'No hits (3 false matches rejected)', '15 Oct'),
 ('Distribuição Hoje (distribuicaohoje.com)', 'PT', 'Retail trade news', 'WordPress REST search, surname + tabac / nicotin / cigarr', '17 Portuguese in-scope MEPs', '51', '19', 'No hits', '15 Oct'),
 ('Financial Intelligence (financialintelligence.ro)', 'RO', 'Business news (covers the tobacco industry)', 'WordPress REST search, surname + tutun / nicotin / tigar', '24 Romanian in-scope MEPs', '72', '167', 'Negrescu x2 (neutral, EU budget); 29 other matches not about tobacco', '15 Oct'),
 ('Agronews (agronews.gr)', 'GR', 'Agricultural press (tobacco growers)', 'Site search, Greek-script surname', '17 Greek in-scope MEPs', '17', '34', 'No tobacco hits (15 other mentions). Limitation: only the first 2 results per query are served', '15 Oct'),
 ('Agronews Castilla y León (agronewscastillayleon.com)', 'ES', 'Agricultural press (tobacco growers)', 'WordPress REST search, surname + tabac (/ nicotin / cigarr for the first 22)', '41 Spanish in-scope MEPs', '89', '90', 'No hits (1 false match rejected)', '15 Oct'),
 ('World Nicotine Congress Brussels 2026 agenda', 'BE', 'Industry-sponsored conference', 'Full agenda read', '—', '', '', 'Fiocchi, Falcone, Weimers (keynotes), Timgren (panel)', '14 Oct'),
 ('GTNF 2024 / 2025 speaker lists', 'GR/BE', 'Industry-sponsored conference', 'Tobacco Tactics and Nicotine360 speaker lists', '—', '', '', '2024: Fiocchi. 2025: no politicians', '14 Oct'),
 ('Global Forum on Nicotine 2025 / 2026 programmes', 'PL', 'Harm-reduction conference', 'Programme and Tobacco Tactics page', '—', '', '', 'No MEP speakers', '14 Oct'),
 ('Lithuanian Business Confederation letter to MEPs (lvk.lt, 15 Jun 2026)', 'LT', 'Business lobby letter (context)', 'Found by web search', '—', '', '', 'Addressed to Auštrevičius and Žalimas, asking them to back the ECON tobacco-tax compromise; lobbying aimed at MEPs, not MEP activity – not scored', '15 Oct'),
 ('Not searchable', '', '', '', '', '', '', 'ECigIntelligence (REST index closed, 401); Sigmagazine IT (age gate); Hipersuper PT and Progresiv RO (search not scriptable); Infoagro ES (no article search); no Lithuanian tobacco/retail trade outlet with a searchable archive found', '15 Oct'),
]
pd.DataFrame(S, columns=['source', 'country', 'type', 'how searched', 'names searched', 'queries', 'articles checked', 'result', 'searched on']).to_csv('raw/trade_sources_searched.csv', index=False)
print('sources', len(S), 'TI rows', len(tid), 'TI current-term MEPs', tid[tid.current_term].id.nunique())
