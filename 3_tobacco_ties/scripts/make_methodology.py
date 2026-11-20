"""Writes 6_trade_archives/METHODOLOGY.md from the v2 trade-press tables."""
import json, pandas as pd

hits = pd.read_csv('raw/trade_press_hits.csv', keep_default_na=False)
src = pd.read_csv('raw/trade_sources_searched.csv', keep_default_na=False)
rej = pd.read_csv('raw/trade_press_rejected.csv', keep_default_na=False)
ti = pd.read_csv('raw/tobacco_intelligence_index.csv', keep_default_na=False)
hits['current_term'] = hits.current_term.astype(str) == 'True'
hits['factor'] = hits.factor.astype(float)
SIG = {'EVENT_IND': 'Industry-event speaker', 'PRESS_IF': 'Industry line', 'PRESS_HF': 'Health line', 'PRESS_N': 'Neutral (logged)'}

def md_table(df, cols, heads):
    out = ['| ' + ' | '.join(heads) + ' |', '|' + '---|' * len(heads)]
    for _, r in df.iterrows():
        out.append('| ' + ' | '.join(str(r[c]).replace('|', '/').replace('\n', ' ') for c in cols) + ' |')
    return '\n'.join(out)

cur = hits[hits.current_term & hits.in_scope.astype(str).eq('True')].copy()
cur['Signal'] = cur.signal.map(SIG)
cur['Counts'] = cur.factor.map(lambda f: 'no (repeat)' if f == 0 else ('half (rapporteur or shadow)' if f == 0.5 else 'yes'))
cur['Link'] = '[' + cur.outlet + '](' + cur.url + ')'
cur = cur.sort_values(['signal', 'mep', 'date'])
earlier = hits[~hits.current_term & (hits.factor > 0)].copy()
earlier['Signal'] = earlier.signal.map(SIG)
earlier['Year'] = earlier.date.astype(str).str[:4]
earlier['Link'] = '[' + earlier.outlet + '](' + earlier.url + ')'
earlier = earlier.sort_values(['mep', 'date'])

n_cur_if = int(((cur.signal.isin(['PRESS_IF', 'EVENT_IND'])) & (cur.factor > 0)).sum())
meps_if = sorted(cur[(cur.signal.isin(['PRESS_IF', 'EVENT_IND'])) & (cur.factor > 0)].mep.unique())
meps_hf = sorted(cur[cur.signal == 'PRESS_HF'].mep.unique())
ti_cur = ti[ti.current_term.astype(str) == 'True']
nd = json.load(open('raw/scan_v2/national_done.json'))
NQ = sum(int(v['queries']) for v in nd.values()); NA = sum(int(v['checked']) for v in nd.values())

T = f"""# Trade-press and conference search — methodology and findings

EU MEPs and the tobacco industry · searches run 14–15 October 2026 · this file accompanies `trade_press_hits.csv`.

## 1. What this step adds

The meetings register only shows contact an MEP chooses to declare. Trade press shows the other side: which MEPs the
tobacco, vaping and tobacconists' press quotes, interviews, invites or praises, and which MEPs speak at industry-sponsored
conferences. It is the closest EU equivalent to the newspaper trail used for the Japan dashboard.

**Scope:** the 374 MEPs from the 12 countries who sit on SANT, INTA, SEDE, ENVI, AGRI, LIBE or ECON.
**Period scored:** current term, from 16 July 2024. Older items are listed as "earlier record" and not scored.

## 2. Findings in brief

- **{n_cur_if} current-term items put {len(meps_if)} in-scope MEPs on the industry side:** {', '.join(meps_if)}.
- **The strongest signal is the conference stage.** Four in-scope MEPs spoke at the World Nicotine Congress in Brussels
  (March 2026, sponsors incl. BAT, JTI and Imperial Brands): Fiocchi, Falcone and Weimers gave keynotes and Timgren sat on a panel.
  Fiocchi also spoke at the 2024 Global Tobacco & Nicotine Forum in Athens.
- **Swedish MEPs dominate the press quotes** (Weimers, Polfjärd, Teodorescu Måwe, Tobé), almost all defending snus and nicotine pouches.
  This is cross-party Swedish policy, so the spreadsheet notes say to compare them with other Swedish MEPs.
- **Italy's tax-file MEPs** (Falcone, Pedullà) argued the industry's case in the November 2025 tax hearing and in interviews;
  as rapporteur/shadow rapporteur their press items count half.
- **{len(meps_hf)} MEPs appear on the health side** in the trade press: {', '.join(meps_hf)}.
  Castillo appears on both sides (Le Monde du Tabac vs Euronews via EU Reporter), matching his mixed plenary speech.
- **The national retail and farm press in Poland, Czechia, Hungary, Portugal, Greece, Spain and Romania adds nothing on MEPs:**
  {NQ} queries and {NA} articles read found no MEP in a tobacco item except two neutral budget remarks by Victor Negrescu (RO).
  The tobacco stories these outlets do run quote ministers, companies and growers rather than MEPs.
- **Earlier record (not scored)** sharpens three profiles: Liese attended World Vapers' Alliance campaign launches at the
  Parliament (2021–22); Zdechovský wrote or was covered on illicit cigarette trade in Le Monde du Tabac (2017–19, incl. a
  reproduced op-ed); Gahler hosted harm-reduction events as Kangaroo Group president (2020–21).
- **Tobacco Intelligence (paywalled)** names {ti.id.nunique()} in-scope MEPs in {len(ti)} articles ({ti_cur.id.nunique()} MEPs since July 2024; Kubín most often).
  The articles cannot be read, so this is shown as a separate, unscored column.

## 3. How outlets were chosen

1. **Tobacco and nicotine trade press** with a searchable archive: Le Monde du Tabac (FR tobacconists), Deutsche Tabak-Zeitung (DE),
   Tabaccai.it (IT tobacconists' federation), Tobacco Reporter (international), Vaping Post, 2Firsts (vape/nicotine industry), Filter
   (harm reduction) and Vejpkollen (SE nicotine consumers).
2. **Retail and agricultural trade press** where no tobacco title exists, chosen because they run tobacco sections or cover tobacco
   growers: Wiadomości Handlowe (PL), Zboží & Prodej (CZ), Trade magazin (HU, covers the national tobacco-shop network),
   Distribuição Hoje (PT), Financial Intelligence (RO, business news covering the tobacco industry), Agronews (GR) and
   Agronews Castilla y León (ES, covers Extremadura tobacco growers).
3. **EU Reporter**, a Brussels site that publishes sponsored and unsolicited articles, including many on nicotine.
4. **Paywalled intelligence services:** Tobacco Intelligence (index only) and ECigIntelligence (closed).
5. **Conference agendas:** World Nicotine Congress 2026, Global Tobacco & Nicotine Forum 2024–25, Global Forum on Nicotine 2025–26.

Outlets were found by web search in each language (terms such as "estanqueros revista", "portal branżowy tytoń",
"trafik szaklap", "καπνοπαραγωγοί") and checked by hand for a working archive search.

## 4. Search procedure

All searches ran inside a browser tab opened on each outlet, so requests came from the site's own pages.

**Name lists.** National outlets: that country's in-scope MEPs (SE 16, DE 74, IT 63, FR 54, PL 30, CZ 19, HU 12, PT 17,
RO 24, GR 17, ES 41). Greek names were taken in Greek script from the Parliament's Greek-language MEP pages.
International outlets (Le Monde du Tabac, Vaping Post, Tobacco Reporter, 2Firsts, Filter, Tobacco Intelligence): all 374.
On 14 October Vaping Post and Tobacco Reporter had been searched for an 84-MEP shortlist only; on 15 October both were re-run for all 374.

**Queries.**
- Tobacco/vape outlets: the quoted full name (e.g. `"Pietro Fiocchi"`), through the site's WordPress search API
  (`/wp-json/wp/v2/search?search=...`) or its own search page.
- General retail/farm outlets: surname plus a tobacco word stem in the local language, so only tobacco items come back
  (CZ tabak/nikotin/cigaret, HU dohány/nikotin/cigarett, PT/ES tabac/nicotin/cigarr, RO tutun/nicotin/tigar).
  Poland and Greece: surname only (the site search does not combine terms).
- EU Reporter: reversed — all 405 articles matching tobacco, nicotine, vaping, snus, e-cigarette or smoke-free were
  downloaded and each was checked for all 374 names.
- Where a site returned an error page (rate limit), the query was retried with a slower pace (Le Monde du Tabac: 68 names).

**Verification of each result.** Every result article was opened and its main text extracted. A match needed the surname
(accents removed, last one or two letters dropped to allow for case endings in Polish, Czech, Lithuanian, Greek and
Hungarian) with the first name within 40 characters on either side. A second check flagged whether the article mentions
tobacco, nicotine, vaping, snus or excise. A first version of the text extractor sometimes read a teaser box instead of the
article; it was fixed during the run and the affected outlets (Tobacco Reporter, 2Firsts, Wiadomości Handlowe, Financial
Intelligence) were searched again. Vaping Post was not re-run (its first 130 names used the old extractor), but every
Vaping Post item known from 14 October was found again.

**Manual review.** Every remaining match was read in context and classified:
- `EVENT_IND` – speaker at an industry-sponsored conference;
- `PRESS_IF` – quoted, interviewed, op-ed or event appearance backing the industry line (harm reduction, against bans or taxes,
  defending tobacconists or growers);
- `PRESS_HF` – quoted backing tobacco control;
- `PRESS_N` – neutral mention (rapporteur named, budget remark): logged, not scored;
- repeats of an item already counted (another language version, a back-reference, a report of a talk already listed) keep
  their signal with count factor 0;
- false matches (another person with the same name, an unrelated article) are moved to `rejected_matches.csv`.

**Dates** come from the article's publication metadata (WordPress API for Le Monde du Tabac; page date for 2Firsts).

## 5. Outlet-by-outlet log

{md_table(src, ['source', 'country', 'type', 'how searched', 'names searched', 'queries', 'articles checked', 'result', 'searched on'], ['Source', 'Country', 'Type', 'How searched', 'Names', 'Queries', 'Articles read', 'Result', 'Date'])}

## 6. Findings — current term (from 16 July 2024), in-scope MEPs

{md_table(cur, ['mep', 'country_code', 'group', 'date', 'Signal', 'Counts', 'what', 'Link'], ['MEP', 'Country', 'Group', 'Date', 'Signal', 'Counts', 'What the item says', 'Source'])}

Out of scope: Johan Danielsson (SE, S&D, no seat on the 7 committees) is quoted defending white snus (Vejpkollen, 12 Oct 2026).

## 7. Earlier record (before 16 July 2024, not scored)

{md_table(earlier, ['mep', 'Year', 'Signal', 'what', 'Link'], ['MEP', 'Year', 'Signal', 'What', 'Source'])}

## 8. Rejected matches

{len(rej)} matches were rejected after reading (listed in `rejected_matches.csv`), plus these in the national scans:
Ivan David (CZ) matched "Ivan Indráček … Dávid Halász"; Eszter Lakos (HU) matched the words "lakosság" and "termesztés" in
three tobacco-growing articles; Juan Fernando López Aguilar (ES) matched "Juan Moreno … Eduardo López"; Nicolas Bay (FR)
matched Nicolas Bays, a different deputy. In Romania 29 matches were general political articles where a tobacco word
appeared elsewhere on the page.

## 9. How press items are scored (Weights sheet, editable)

Speaker at an industry-sponsored conference +3 · press item backing the industry line +1 · press item backing the health line −1 ·
neutral mention 0 (logged) · items given as rapporteur or shadow rapporteur × 0.5 · repeats × 0.

## 10. Limitations

- Site search engines differ; a name written without the first name, or only in an inflected form the search does not match,
  can be missed. Polish and Greek searches used the surname alone.
- Agronews (GR) serves only the first two results per query, so Greek coverage is thin.
- Tobacco Intelligence articles are paywalled; its matches show that the service writes about an MEP, not what it says.
- ECigIntelligence (index closed), Sigmagazine (IT, age gate), Hipersuper (PT) and Progresiv (RO) could not be searched.
  No Lithuanian tobacco or retail trade outlet with a searchable archive was found; the Lithuanian Business Confederation's
  15 June 2026 letter to Auštrevičius and Žalimas (asking them to back the ECON tax compromise) is recorded as context only.
- Being quoted in trade press is public advocacy, not evidence of payment. Outlet ownership and funding were not checked.

## 11. Files in this folder

- `trade_press_hits.csv` – every accepted item (current term and earlier), with signal, count factor, link and how it was found
- `sources_searched.csv` – the outlet log in section 5
- `rejected_matches.csv` – false matches removed after reading
- `tobacco_intelligence_index.csv` – Tobacco Intelligence index matches (unscored)
- `raw/` – the reviewed scan results per outlet (JSON)
- `../scripts/scan_trade_press.js` – the browser scanner (paste into the console of the outlet's page, then call `__start(...)`)
- `../scripts/make_press_v2.py` and `make_methodology.py` – rebuild the CSV files and this document
"""
open('pkg/EU_MEPs_tobacco/6_trade_archives/METHODOLOGY.md', 'w').write(T)
print(len(T), n_cur_if, meps_if, meps_hf)
