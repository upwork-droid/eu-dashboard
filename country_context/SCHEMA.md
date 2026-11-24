# Country context for MAIA: format

One JSON file per member state in `research/<ISO2>.json` (and `research/EU.json` for the EU row). Researched with sources,
then checked by three independent fact-checkers (`fact_check/checker_<n>.json`). MAIA adds a country's notes to answers
about its MEPs (see `docs/chatbot_plan.md`, `member_states`).

## Every fact

```json
{"value": "plain-English statement, specific (names, dates, numbers)",
 "sources": ["https://… (official first: legislation portal, government, European Commission, WHO; then reputable outlets)"],
 "source_date": "YYYY-MM-DD or YYYY-MM (when the source says it was true)",
 "confidence": "high | medium | low",
 "note": "anything uncertain, conflicting sources, or 'unknown' with why"}
```

Rules: never guess. If it can't be found, `"value": "unknown"` with a note. Every value needs at least one source that
states it. Prefer the newest source (today is 24 Nov 2026). Laws: name the law and its year. Numbers: give the unit and
the year (e.g. excise in EUR per 1,000 cigarettes, 2026).

## A member state file (`research/DE.json`)

```json
{
 "country": "Germany", "iso2": "DE", "researched_on": "2026-11-24",
 "politics": {
   "national_parliament": F,          // name(s) of the chamber(s)
   "head_of_government": F,           // name, party, since when
   "governing_parties": F,            // the coalition now
   "last_national_election": F,       // date
   "next_national_election": F        // date or due year
 },
 "languages": F,                      // official languages
 "tobacco_bodies": {
   "industry": F,                     // manufacturers present, factories (where), national companies
   "growers": F,                      // tobacco growing and growers' associations (or none)
   "control": F,                      // main tobacco-control NGOs, coalitions, health-ministry body
   "parliamentary_groups": F          // any parliamentary group on tobacco, vaping or harm reduction (or none found)
 },
 "tobacco_regions": F,                // regions with factories or growing
 "product_words": F,                  // national-language words for: heated tobacco, e-cigarette, nicotine pouch, snus
 "laws": {
   "tpd_transposition": F,            // the law that wrote Directive 2014/40/EU into national law, year; stricter where?
   "smoke_free": F,                   // indoor public places, hospitality, outdoor (terraces, playgrounds), cars
   "excise_cigarettes": F,            // current excise per 1,000 cigarettes / per pack and compared with the EU minimum
   "flavours": F,                     // characterising flavours (cigarettes: EU ban); e-cigarette / heated tobacco flavours
   "e_cigarettes": F,                 // national rules beyond the TPD: tax, flavour bans, disposables ban, online sales
   "heated_tobacco": F,               // tax category, flavours, rules
   "nicotine_pouches": F,             // allowed? nicotine cap? sales age? tax?
   "advertising": F,                  // beyond Directive 2003/33/EC: outdoor, point of sale, sponsorship
   "packaging": F,                    // plain packaging? beyond TPD warnings
   "sales_age": F                     // minimum age for tobacco / e-cigarettes / pouches
 }
}
```

## The EU row (`research/EU.json`)

```json
{
 "country": "EU", "researched_on": "2026-11-24",
 "primacy": F,                        // EU law takes precedence over national law where the EU has acted (source)
 "tpd": F,                            // Directive 2014/40/EU: what it harmonises; a directive, written into national law
 "room_to_go_further": F,             // what member states may do beyond it (e.g. Art. 24: plain packaging; products it doesn't cover)
 "tpd_revision": F,                   // status of the revision / evaluation of the TPD as of now
 "excise": F,                         // Directive 2011/64/EU minimum rates; status of its revision
 "advertising": F,                    // Directive 2003/33/EC
 "smoke_free": F,                     // Council Recommendation(s) on smoke- and aerosol-free environments
 "nicotine_pouches": F,               // not covered by the TPD? where they are regulated instead
 "snus": F,                           // the EU ban on oral tobacco and Sweden's exception
 "fctc": F                            // the EU and the WHO Framework Convention on Tobacco Control
}
```

`local_facts.json` holds what the project already has per country (national parties in the EP with their groups and
MEP counts; whether its MEPs were searched for tobacco ties; the screening's national-context notes): use it, don't
re-research it.

## Fact-check file (`fact_check/checker_<n>.json`)

```json
{"checker": 1, "checked_on": "2026-11-24",
 "verdicts": [{"file": "DE", "field": "laws.sales_age",
               "verdict": "confirmed | wrong | partly | unverifiable",
               "correct_value": "only when wrong or partly",
               "sources": ["what the checker read"],
               "note": "why"}]}
```
