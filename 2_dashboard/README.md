# EU TPD dashboard (European Parliament · MEPs) — source

The same dashboard as the Japan Diet one, rebuilt for the European Parliament. It has the same layout, colours, pages and controls, retargeted to MEPs, member states and EP political groups.

## Build

```bash
cd 2_dashboard
pip install openpyxl        # once (only needed for an .xlsx member sheet)
python3 build_map.py
```

- Writes `../eu_tpd_dashboard.html`: one self-contained file you can open in any browser.
- Also writes `output/pub/`, the version to publish or host:
  - `index.html` is the app and `data.js` is its data, so the data can be swapped without touching the app.
  - `photos.js` and `photos.json` are the photo side files.
- Also writes `output/people.json`, which `export_excel.py`, `export_bundle.py` and `export_for_chroma.py` read.
- With no member sheet, the build reports that it is building the empty dashboard. Every page then shows a "No MEP data yet" note.

## Pages

| Link ending | Page |
|---|---|
| `#map` (default) | Map of the 27 member states, shaded by activity, with one dot per MEP. Neighbouring countries are drawn in grey for context only. The rail has search, timeline, platform switch, post sliders and filters for political group, leadership post, committee and committee role (chair, vice-chair, full member, substitute). |
| `#tobacco` | Seat chart: MEPs grouped by political group in seating order (The Left → NI), coloured by tobacco evidence. Under it: mixed evidence, plenary quotes, web-search profiles, a group survey table, and the evidence card for each MEP. Each section appears only when it has data. |
| `#parties` | Groups: posts per MEP for each political group, the group table, and the top members per group. |
| `#data` | Data export: filter by group, member state, committee, period, platform and search, then download those exact rows as Excel. |
| `#chat` | "Ask" chat page. It appears only on a hosted build with a chatbot API (`/api/health`). |

## Settings: `config.json`

| Setting | What it does |
|---|---|
| `brand`, `kicker`, `page_title` | Texts in the top bar, the map heading and the browser tab |
| `period_start`, `period_end` | The period counted. If `period_end` is empty, it is the latest post date in the data, or the build date when there are no posts. |
| `windows` | The two periods offered in the Data export (period filter and the Top 20 quick views): a label plus from/to dates (empty = automatic) |
| `meps_sheet`, `posts`, `tobacco_folder`, `comment_cards_folder` | Where the build looks for its inputs. The post-file names default to the same ones the Japan pipeline wrote. |
| `key_ring_levels` | Which leadership levels get the red ring on the map |
| `download_ep_photos` | Optional, default on: fetch a missing MEP photo once from europarl.europa.eu by MEP ID |

## Data

Run the two converters when their sources change, then `python3 build_map.py`:

| Input (path in `config.json`) | Comes from | Made by |
|---|---|---|
| Member sheet: `1_social_media/All_MEPs/EU_Parliament_all_MEPs_enriched.csv` | The EP roster used by the old coverage dashboard, read as it is. Committees (`committee_roles`), leadership posts (`other_parliamentary_positions`, `political_group_role`, committee chairs) and birth year are read from its own columns. | (source file) |
| `1_social_media/all_fb_profiles_posts.csv`, `all_ig_profiles_posts.csv` `all_linkedin_profiles_posts.csv` | `Committiees_enriched/aggregate_analysis_2026-10-14/*_posts_combined.csv` | `1_social_media/make_post_files.py` |
| `3_tobacco_ties/evidence.csv`, `plenary_summaries.csv`, `searched.csv` | `3_tobacco_ties/output/EU_MEPs_tobacco_screen.xlsx` and `5_speeches/speeches_classified.csv` | `3_tobacco_ties/scripts/to_dashboard.py` |
| Photos: `photos/<MEP ID>.jpg` | `political_groups/photos/portraits/` of the old dashboard | copied once |

Platforms: Facebook, Instagram, YouTube, X, LinkedIn and TikTok (each has a slider, a platform button, a KPI and a card panel). An MEP's main and second account on a platform (`<platform>_url` and `<platform>_url_2`) are counted together.
All other links in the roster (websites, blog, TikTok, Bluesky, Threads...) are shown on each card, filterable with "Accounts / websites" in the rail, and exported.
Bios: the EP CV (education, professional and political career) where the MEP published one (315); for the other 404, web research of 4 Nov 2026 in `1_social_media/All_MEPs/mep_bios_web_research_2026-11-04.csv` (`bios_sheet` in `config.json`), with its sources and a confidence level shown on the card. YouTube videos come from the YouTube scraper's video inventory (`1_social_media/YouTube/`, copied from `October 2026/EU_MEPs_YT`; dates only, no likes). No X post file yet; `5_member_analysis/clustering/` is empty.

## Commissioners (Map page switch)

Photos: `photos/<name>.jpg` (e.g. `photos/glenn_micallef.jpg`), the official portraits from the College of Commissioners page, commission.europa.eu/about/organisation/college-commissioners_en (taken 17 Nov 2026, cropped to head and shoulders). To change one, replace the file and rebuild.

The **MEPs / Commissioners** switch at the top left of the map changes the view to the College of Commissioners.

- Each member state is coloured by its Commissioner's European political family and labelled with the Commissioner's name. There are no dots in this view.
- The rail lists all 27 Commissioners: the President, the High Representative, the Executive Vice-Presidents and then the Commissioners. Click a country or a name to open the card: portfolio, party, tobacco file, social links, and a link back to that country's MEPs.
- The list is in `data/commissioners.csv` (von der Leyen II College, checked 17 Nov 2026). Edit it if the College changes. The `*_url` columns hold each Commissioner's official accounts, as listed on their profile page on commission.europa.eu (collected 17 Nov 2026; source in `accounts_source`). They show as links on the cards. Since 9 Dec 2026 the list also has each Commissioner's `mep_id` (990001–990027, by protocol order, outside the EP's ids), `tiktok_url` and a second Facebook page (`facebook_url_2`), and the accounts the Commissioners' post delivery had that the profile pages didn't (named in `accounts_source`).
- Each Commissioner is built as the same record as an MEP, so the card is the MEP card: party, member state and age, post, background, education, previous posts (Wikipedia, read 17 Nov 2026; the link is on the card), the social media panels, and links. The Committees block is replaced by the Commission post, and the tobacco seat-chart button by the tobacco file.
- Posts are counted from the same post files as the MEPs', matched by account URL (a second account too, as for MEPs). Their posts arrive like an MEP's: `1_social_media/post_texts.py <platform> <delivery> --commissioners` (finds each account in this list, translates what the delivery didn't), then `scripts/add_posts.py <platform> <the folder it prints>`. `1_social_media/commissioners.py` is the one place every step reads them from; the EP member list stays MEPs only.
- The Commissioners have their own period and timeline (9 Dec 2026): from their first collected post to their last (now 7 Nov 2025 – 7 Dec 2026, 57 weeks), in their own weeks. In the Commissioners view a timeline of all their weekly posts sits above the list; its range sets what every Commissioner card counts (posts, reactions, weekly bars). The MEPs' period and timeline are untouched (their end is still the latest MEP post), so no MEP number changes. To fix the dates, set `commissioner_period_start` / `commissioner_period_end` in config.json (YYYY-MM-DD; empty = from the data).
- Tobacco page, "MEPs | Commissioners" switch (9 Dec 2026; only in a build with their posts): the College in protocol tiers with the tobacco file and how many of their own posts mention tobacco or nicotine; a name opens their card with the platforms' "what they post about" sections (the MEPs' cards, from the same post_topics files, on their own period). No seat chart or evidence colours: no public-record screen was done for them. MAIA's files (export_platform_cards.py) stay MEPs only.
- An Instagram collaboration post that is already an MEP's stays the MEP's (posts are kept once, by post id).
- MAIA doesn't have the Commissioners yet: `add_posts.py` leaves them out of the MAIA commands it prints.
- Photos: put a portrait in `photos/` named after the Commissioner (for example `oliver_varhelyi.jpg`, lower case with no accents) and rebuild.
- `tobacco_file` marks the Commissioners who handle a tobacco file (Várhelyi: TPD; Hoekstra: tobacco taxation). Their names are shown in purple on the map.
- Label positions for small countries are in `COM_OFF` in `template/tail.html`.

## How fresh the numbers are (checked 17 Nov 2026)

| Platform | Posts up to | Collected | Source | What is counted |
|---|---|---|---|---|
| Facebook | 22 Oct 2026 | 17–21 Oct | `Committiees_enriched/aggregate_analysis_2026-10-14/facebook_posts_combined.csv` | all posts, reactions |
| Instagram | 24 Oct 2026 | Oct; likes re-collected to 11 Nov | `instagram_posts_combined.csv` + `IG_translated_comments/` | all posts; likes = the higher of the two collections |
| LinkedIn | 25 Oct 2026 | Oct | `linkedin_posts_combined.csv` | all posts, reactions |
| YouTube | 26 Oct 2026 | 27 Oct | `YouTube/youtube_video_inventory.csv` | all videos; no likes |
| X | 30 Oct 2026 | 30 Oct–16 Nov | `X_translated_comments/` | only posts that drew comments; no reactions |
| TikTok | 30 Oct 2026 | 27 Oct–11 Nov | `TT_translated_comments/` | only videos that drew comments; no reactions |

No follower counts in any file. The X and TikTok post dates come from the post IDs.

To update: replace the exports / comment folders above, then run, in `1_social_media/`, `python3 make_comment_post_files.py` and `python3 make_post_files.py`, then `python3 2_dashboard/build_map.py`.

## Files

| Path | What it is |
|---|---|
| `build_map.py` | Reads the inputs, joins everything, fills the template, writes the HTML and `output/` |
| `config.json` | Settings (above) |
| `template/head.html` | Styles: colours (light and dark), fonts, layout. EP group colours are the `--g-*` tokens. |
| `template/tail.html` | Page layout and all logic (JavaScript with D3.js): map, dots, filters, timeline, cards, search, and the other pages |
| `data/europe.geojson` | Map shapes: the EU-27 (English and national-language names, ISO codes) plus neighbouring countries. Natural Earth 1:50m, public domain. |
| `comment_cards.py` | Optional: attaches the comment cards (what commenters say) from `../5_member_analysis/clustering/` |
| `export_excel.py` | Writes `../1_social_media/meps_activity.xlsx` from `output/people.json` |
| `export_bundle.py` | Writes `../hosting/`, the site plus clean data tables, for deployment. Runs after every build. |
| `export_for_chroma.py`, `load_to_chroma.py` | The MEP cards as Chroma records for the chatbot |
| `photos/` | MEP portraits (`<MEP ID>.jpg`), resized into the page |

## Common edits (in `template/tail.html` unless noted)

| Want to change | Look for |
|---|---|
| Dot sizes | `const rScale = d3.scaleSqrt().range([2, 10])` |
| Map frame / projection | `d3.geoMercator().rotate([-10, 0])` (flat Mercator, as in online maps; areas grow towards the north) |
| Group order, names, colours | `GROUPS` in `build_map.py`; colours are `--g-*` in `template/head.html` |
| Committee names | `COMMITTEES` in `build_map.py` (EP 10th term) |
| Tobacco categories | `TB_CAT` and `tbCat()` (the same rule is in `export_for_chroma.py`, `seat()`) |

## LinkedIn: who engages (member card)

A section at the end of each MEP's card. It shows what they post about, their most-reacted posts and the reaction types. It also shows who reacts and comments: job groups and industries, the people who engage most (with their jobs), top commenters, the most prominent engagers, organisations, and fellow MEPs. A "How this was collected" note closes the section.

- Source: the processed LinkedIn JSONs (`~/Downloads/Linkedin_processed_data/*_posts_data_processed.json`, one per account).
- To update: `cd 1_social_media && python3 make_linkedin_audience.py` (or pass the folder as the first argument). This writes `1_social_media/linkedin_audience_summary.json` (plus one file per account in `linkedin_audience/`). Then rebuild.
- Accounts are matched to MEPs through `linkedin_url` / `linkedin_url_2` in the MEP sheet. Fellow MEPs among the engagers are matched by full name.
- Tobacco on LinkedIn: `1_social_media/linkedin_tobacco_scan.py` matches each engager's LinkedIn headline against tobacco and nicotine companies, trade and retail associations, lobbying firms with tobacco clients and vaping/anti-tax front groups (and, on the other side, tobacco-control and health groups). It also finds the MEP's own posts that mention tobacco. Matches checked by hand are in `1_social_media/linkedin_tobacco_review.csv` (decision none / ind / ctl, with a note); edit that file to correct one, re-run the scan, then rebuild.
- Up to 100 reactors were read per post, so for big posts the people lists are a sample; the card says how many posts hit that limit.

## Tobacco: the full public record (member view)

`3_tobacco_ties/scripts/to_dashboard.py` writes the scored `evidence.csv` (seat-chart colours and scores, unchanged) plus the rest of the verified record, which the member view on the Tobacco page shows as context, not scored:
- `record_extra.csv`: the earlier record (before 16 Jul 2024), neutral mentions, and press coverage of items already counted.
- `screen_meps.csv`: each screened MEP's tier, score, rank in country, distinct industry organisations met, reviewer note and national context.
- `screen_entities.csv`, `screen_checked.csv`, `screen_about.csv`: the method, shown in "How the public search was done" at the end of the Tobacco page.
- The votes come straight from `4_votes/`: 32 tobacco roll-call votes, with each MEP's position (12 countries).

Not shown: the Tobacco Intelligence index (paywalled, not verified) and the rejected false matches.
After changing the screen spreadsheet: run `python3 3_tobacco_ties/scripts/to_dashboard.py`, then rebuild.
