# MAIA, the EU chatbot: plan (draft, 23 Nov 2026)

A chatbot for the EU dashboard: questions about the 719 MEPs answered from their comments, posts, tobacco evidence and
profiles, with the same retrieval design as KAI (Japan) and the component split of ARIA. Its name is **MAIA**.

**In one paragraph.** Four parts, each its own repository and deploy: a **database** (Postgres 17 + pgvector on Cloud
SQL, Google's managed Postgres, in Singapore: backups and patches looked after by Google), an **ingestion service**
(a Cloud Run job: an admin uploads a file, checks the plan, presses Run; the add path runs in the cloud with that admin's
ICA key and loads the database), a **backend** (KAI's router → scope → retriever → answer → verify pipeline, moved from
SQLite + Chroma onto Postgres and given an EU adapter) and the **frontend**, the EU dashboard that is already live (its
chat panel already speaks KAI's API). Sized for **at most 7 users**: everything that can scale to zero does. About
**$150–165 a month** (the database always on) plus **~2–3 cents a question**, about **5.5–6.5 weeks** of work. Answers in
English.

**Diagrams** (as KAI's): [what is in the database](diagrams/eu_chatbot_data_structure.png) and [how it works](diagrams/eu_chatbot_how_it_works.png); the `.excalidraw` files next to them open in Excalidraw for editing, and `diagrams/make_diagrams.py` redraws both.

Sources for this plan: KAI (`IG_FB_YT_politican_analysis_v2/6_chatbot`, incl. `docs/multi_country_plan.md`), ARIA
(`October 2026/aria/`: mmodalrag-db, ingestion-pipeline, mmodalrag-be, mmodalrag-fe) and this project's data as of 23 Nov.

---

## 1. Why this design (and not the alternatives)

| Choice | Chosen | Rejected, and why |
| --- | --- | --- |
| Overall shape | **Four components** (db / ingestion / backend / frontend), as ARIA | **KAI's one container with the data baked into the image.** KAI ships a 159 MB SQLite and a 1.6 GB Chroma inside the image. The EU has 11.46M comments, 63 times Japan's 182k: tens of GB, so every data change would mean a multi-GB rebuild and deploy. |
| Sized for | **At most 7 users, rarely all at once**: the smallest database that holds the search indexes in memory, the backend and ingestion scaling to zero, pay per run | Always-on machines sized for scale: paying all month for capacity nobody uses. |
| Where the data lives | **Postgres 17 + pgvector, one store for facts, text and vectors** | **SQLite + Chroma (KAI):** two stores to keep in step, Chroma needs the whole index in memory, and KAI's word search (`LIKE` over every comment, 110–170 ms per word at 182k) would take seconds per word at 11.5M. **A managed vector service** (Vertex Vector Search, Pinecone): the facts would still need SQL, so two stores again, at a higher cost. |
| Who runs Postgres | **Cloud SQL** (managed): automatic daily backups with point-in-time restore, patches by Google, no machine to look after. 2 vCPU, 8 GB, no failover copy | **A VM, as ARIA** (~$110–130 a month, ~$20–40 less): backups, patches and the machine would be ours to look after, which doesn't fit "it works when one of us isn't there". Nothing MAIA does needs a VM's compute: at question time the database only looks up, counts, searches words and one small index, and re-checks ~400 vectors; the AI work happens at OpenAI. |
| How data gets in | **Ingestion as a service**: a Cloud Run job started by an upload; any admin can add a file, check the plan and run it, with their own ICA key | **A script on one person's Mac** (`add_data.py` today): works only when that person and their laptop are there, and the pipeline's data lives on one laptop. |
| LinkedIn (and later platforms) | **Separate `platform_cards`** (one card per MEP per platform, matched by `mep_id`) **and `platform_posts`** (their single posts, searchable and quotable); LinkedIn first | **Inside the member cards:** commenters' points and the MEP's own posts side by side (an answer could put commenters' words in the MEP's mouth), and filters such as stance that mean nothing for posts. The cost of keeping them apart: a second search path, handled by its own strategy and rules (§5). |
| Region | **Everything in asia-southeast1 (Singapore)**, next to the dashboard and KAI | ARIA has its database in Hong Kong and its backend in Singapore (OpenAI blocks Hong Kong), so every query crosses regions. |
| Searching 11.5M comments by meaning | **One small "binary" vector index over every comment, then an exact re-check** (pgvector `binary_quantize`: 128 bytes a comment, about 1.5 GB in all) | **A full vector index** (HNSW on full vectors): needs ~30–40 GB of memory, about $350–450 a month. **Vectors only for themes and cards:** cheap, but "what do commenters say about vaping, across all MEPs" would depend on the themes catching it. If the binary index's recall is too low on the test questions (measured, §7), the fallback is member-by-member exact search. |
| Searching by words | **Postgres full-text search** (an English `tsvector` on the translated text, GIN index): milliseconds | KAI's `LIKE` scan (too slow at this size). |
| Embedding model | **OpenAI `text-embedding-3-large` at 1024 dimensions, as KAI** (decided 23 Nov; its distance thresholds are tuned for it) | **Reuse the clustering's vectors** (`all-mpnet-base-v2`, 768-d, made for 11.42M comments, free): a weaker model, and every KAI threshold would have to be tuned again. Re-embedding costs about **$20 (Batch API)** once, on the OpenAI account ([decision 3](#9-decisions-for-you)). |
| The comment tags (kind, stance) | **Filters and ordering only** (e.g. "critical comments about X", specific comments first as quotes); never reported as a number | **Counting them:** the dashboard's mood (supportive / mixed / neutral / critical) comes from the themes' stances, so a mood counted from the tags would differ from the dashboard, which counts as a chatbot bug. |
| Backend logic | **A copy of KAI's code** (router, scope, gate, strategies, answer, verify), edited for the EU (decided 24 Nov: separate products) | **A shared core for both:** a week more, and only worth it if KAI and MAIA were to share fixes. |
| Countries | **Member states as context:** a `member_states` table (27) whose notes go into answers about that country's MEPs | **A country adapter per member state** (KAI's multi-country idea): the Parliament is one institution; its member states matter as context for the MEPs, not as separate set-ups. |
| Backend logic, retrieval | **KAI's design**, the same modules | **ARIA's LangGraph graph:** a plain top-8 vector search plus text-to-SQL, with no scope rules or gate. |
| Frontend | **The EU dashboard's own chat panel** (already calls `/api/chat/stream`), behind its login, plus admin pages for ingestion | **ARIA's Django frontend:** a second login and a second UI, chat history in each server process's memory. |
| How the backend is protected | **Not reachable from the internet** (Cloud Run ingress "internal") **and** it checks the login cookie itself | **ARIA:** the backend has no login check and its API docs page is public. |
| How the schema changes | **Numbered migrations, recorded in `schema_migrations`** | **ARIA:** its runner replays every migration file on every run. |
| IDs | **`mep_id`** (the Parliament's own number) for members; a **content key** for comments (the same key the tags use) | **List positions** (`m000`–`m718`, as `hosting/data/meps.csv` has now): they shift when the member list changes. |

---

## 2. The parts at a glance

```mermaid
flowchart LR
  A[admin] -->|Add data page| IN[(maia-inbox<br/>uploads)]
  IN --> J[maia-ingest<br/>Cloud Run job:<br/>plan → Run → add path]
  D[(maia-data<br/>the pipeline's data)] <--> J
  J -->|load that MEP| DB[(Cloud SQL<br/>Postgres 17 + pgvector)]
  J -->|new dashboard version,<br/>no traffic until go live| FE
  subgraph gcp [GCP research-tool-pro1, asia-southeast1]
    FE[EU dashboard<br/>nginx + login + admin pages<br/>Cloud Run] -->|/api/chat/stream<br/>private network| BE[maia-be<br/>KAI pipeline on Postgres<br/>Cloud Run, internal, scales to 0]
    BE --> DB
  end
  BE -->|router, answer, verify,<br/>1 embedding per question| AI[OpenAI]
  U[signed-in user] --> FE
```

| Part | Repository | Runs as | Talks to |
| --- | --- | --- | --- |
| **Part 1** · Database | `maia-db` (migrations, users, settings) | Cloud SQL for PostgreSQL 17 + pgvector, private IP only | backend (read-only user), ingestion (writer user) |
| **Part 2** · Ingestion | `maia-ingest` | a Cloud Run job (and the same code on a Mac if needed) | the buckets, the database, ICA, OpenAI (embeddings), the dashboard deploy |
| **Part 3** · Backend | `maia-be` | Cloud Run, internal ingress, 0 instances when idle | database, OpenAI |
| **Part 4** · Frontend | `maia-fe` (the chat panel, its nginx route, the admin pages), served by the EU dashboard (`EU_TPD_dashboard/hosting`) | Cloud Run, already live | backend; starts ingestion runs |

---

## 3. Part 1 · Database (`maia-db`)

**Engine.** Cloud SQL for PostgreSQL 17 with the pgvector extension. Before building, confirm the pgvector version Cloud
SQL offers has `binary_quantize` (0.7+: the small index) and iterative index scans (0.8: enough rows after a filter such
as one member state).

**Instance.** Enterprise edition, **2 vCPU, 8 GB**, **100 GB SSD** (grows on its own), private IP only, no failover
copy, asia-southeast1. Enough for 7 users: the small index (~1.5 GB) and the word index stay in memory. For a full
load and the index build (now and then, 30–90 min) it is resized up for the afternoon and back down after (a resize is a
restart of a few minutes). **Always on for now** (decided 23 Nov); a night-and-weekend schedule could save ~$70 a month
later, at the price of MAIA being off then.

**Tables** (one row per thing; platforms as rows, not columns, a KAI lesson):

| Table | Rows (now) | From | Holds |
| --- | --- | --- | --- |
| `member_states` (new) | 27 + one EU row | the MEP list; `3_tobacco_ties/screen_meps.csv` (national context, 10 of the 12 searched countries); the rest researched once and checked by hand (see below) | **country context, the same as KAI has for Japan:** the national parliament and government, last and next national election; languages; national parties (local names, aliases, EP group, local leadership titles); the tobacco bodies in the country (manufacturers, growers' associations, tobacco-control groups, any parliamentary tobacco group); tobacco regions (factories, growing: e.g. "Tobacco growing in northern Greece; Papastratos (PMI)"); product words in the national language (heated tobacco, e-cigarettes, nicotine pouches, snus); whether and where its MEPs were searched for tobacco ties (12 of 27 countries). **Plus its tobacco laws** (smoke-free rules, excise compared with the EU minimum, flavours, e-cigarettes and heated tobacco, nicotine pouches, advertising, packaging, sales age), each dated and sourced. **The EU row** says how EU law and national law relate (below). Added to answers about that country's MEPs |
| `members` | 719 | `hosting/data/meps.csv`, MEP list | name, EP group, national party, member state, committees, leadership, bio summary, tobacco category. **Not**: emails, phone numbers, assistants (the MEP list has them; never loaded) |
| `member_accounts` | ~2,000 | MEP list + `1_social_media/added/accounts.csv` | one row per account and platform, incl. second accounts |
| `platform_stats` | 719 × platforms | `meps.csv` | followers, posts, reactions per platform and period |
| `weekly_activity` | 58,774 | `hosting/data/weekly_activity.csv` | posts and reactions per member, platform and week |
| `posts` | ~394k | `1_social_media/all_*_posts.csv` | date, link, reactions, comments per post (no text) |
| `evidence` | 430 (+27 plenary, +115 earlier-term) | `hosting/data/evidence.csv`, `3_tobacco_ties/` | side (industry / control), strength, type, date, source link |
| `votes` | 32 votes, 16,188 positions | `3_tobacco_ties/4_votes/` | how each MEP voted on the tobacco files (new compared to KAI) |
| `edge_cases` (new, by hand) | – | `edge_cases.csv`, written by hand | hand-checked notes for one MEP or for a group, party, member state or topic (`match_terms`, in English and other languages), with source, who checked it, when, active / retired; fetched by exact match through the gate and cited. KAI's diagram proposes it; KAI hasn't built it yet |
| `themes` | 21,090 | `5_member_analysis/clustering/clusters.csv` | each comment theme: label, description, stance, share, example. **From the clustering, not the tagging:** each MEP's comments on a platform grouped by meaning, then named by an AI. A facts table as in KAI; the top 5 per platform are also member-card points |
| `member_summaries` | 684 | `clustering/member_analysis.csv`, `members/<id>.json` | posts about / loved for / criticised for / caveats, overall mood |
| `cards` (member cards) | 19,355 | `2_dashboard/output/chroma/member_cards.jsonl` | KAI's "cards": profile, overview, top themes, posts about, loved / criticised for, evidence, plenary. Vectors + full-text |
| `platform_cards` (new) | ~1,300 points | the processed LinkedIn data (`linkedin_audience_summary.json`, the LinkedIn tobacco scan) | one card per MEP per platform with their own posts, matched by `mep_id`: what they post about, who engages, tobacco on that platform, top posts. **LinkedIn first** (~330 cards); more platforms later as rows. Vectors + full-text |
| `platform_posts` (new) | 24,542 | `LI_translated_comments/linkedin_posts_translated.csv` | the MEPs' own single posts (LinkedIn: 331 MEPs; the only platform with their own words so far): date, link, original + English text, comments. Searched by words and meaning within the MEP, quoted when asked (decided 23 Nov). Vectors + full-text |
| `comments` | 11,459,585 | `clustering/members/<id>_comments.csv` + the tags | member, platform, post, date (Facebook: the post's date), likes, theme, kind and stance tags (filters only), English + original text, `tsvector`, vector. **Not**: commenter names or IDs |
| `comment_repeats` | – | the preprocessing's not-usable rows | the copies set aside as repeats, so "+n similar" can expand |
| `linkedin_audience` | 330 MEPs | `linkedin_audience_summary.json` | industries, seniority, organisations and the **named engagers** (shown, as on the dashboard: decided 23 Nov) |
| `ingest_runs`, `schema_migrations` | – | ingestion, migrations | one record per run (§4) and which migrations ran |

**Country context: EU law and national law.** The EU row holds, in plain words and with sources, how the two levels
relate, so MAIA can answer "does the EU rule or the national one apply?": EU law takes precedence over national law where
the EU has acted; the Tobacco Products Directive is a directive, so each country writes it into its own law (on time or
late) and may go further in some areas (e.g. plain packaging); excise has EU minimum rates and countries set their own
above them; some products are outside the directive (e.g. nicotine pouches), so national rules differ; Sweden keeps snus,
which the rest of the EU bans. Each country row says how its law sits against these (written in, stricter, late). These
facts are not in the project yet: **a research step** (European Commission pages on the directive's transposition,
national laws, the Tobacco Control Scale for Europe, WHO) fills them once, checked by hand and dated like the edge cases,
and updated when a law changes ([decision 11](#9-decisions-for-you)).

**Indexes.** `comments`: B-tree on (member, platform) and on theme; GIN on the `tsvector`; HNSW on
`binary_quantize(vector)::bit(1024)` (~1.5 GB); the nearest ~400 are re-checked with the full vectors (`halfvec(1024)`,
~23 GB, on disk). `cards`, `platform_cards` and `platform_posts`: a normal HNSW index and a word index each (small).

**Size.** Comment text ~3 GB, vectors ~23 GB, indexes ~5–7 GB, the rest < 1 GB: **about 35–40 GB**.

**Users.** `maia_admin` (migrations), `maia_ingest` (writes), `maia_read` (the backend: read-only, so a bug in it can
never change data). Passwords in Secret Manager.

**Migrations.** Numbered SQL files (`001_members.sql`, …), run once each and recorded in `schema_migrations`.

**Backups.** Cloud SQL's automatic daily backups (7 kept) and point-in-time restore (7 days), a monthly export to Cloud
Storage, and one restore tested at the start and written down.

---

## 4. Part 2 · Ingestion as a service (`maia-ingest`)

**Two paths, as KAI's:** cards and facts (member cards, platform cards and posts, facts tables, edge cases), and the comments
(translated comments with their themes and tags). Both use the same embedding model and loader. It reads only finished
outputs; the comment analysis itself (clean, cap, tag, cluster) runs inside the add path, below.

**Where things live (Cloud Storage):**

- `maia-inbox/<date>_<admin>/`: every upload, kept as it came.
- `maia-data/`: **the one copy of the pipeline's data** (translated comments, cleaned and capped files, member files,
  clustering outputs, LinkedIn data), which every run reads and writes. Runs on a Mac pull from it and push back.
- `maia-data/_replaced/<run>/`: every file a run replaced, so a run can be undone.

**Adding a file (any admin):**

1. **Upload** on the dashboard's *Add data* page (admins only) → `maia-inbox`.
2. The upload starts the job in **check mode**: it works out the platform, the MEP and the account and shows the plan
   (rows in, rows left out, files it would replace) on the *Runs* page. Nothing is written.
3. An admin presses **Run**. The job runs the add path in the cloud with **that admin's ICA key**: prepare → clean →
   cap → tag → cluster (the embedding model on CPU, fine for one MEP) → posts → platform card → load that MEP into the
   database (one transaction) → rebuild the dashboard → deploy it as a new version **with no traffic**.
4. An admin checks the new version and presses **Go live**. Nothing public changes without a person.

**Keys.** Each admin saves their ICA key once on the *Keys* page; it goes to Secret Manager under their name, readable
only by the job, and is never shown again. A run uses the key of the admin who pressed Run.

**What goes where: one record per run** (`ingest_runs`, shown on the *Runs* page): who uploaded which file and when, the
plan, who pressed Run with whose key, each step's status, time and log, what changed where (which file in `maia-data`,
which tables and which MEP's rows, which dashboard version), who pressed Go live. **One run at a time**: a second
upload waits its turn, so two admins never change the same files at once. Only `eu-admin` can upload, run or go live.

**Full load** (once, and after a full pipeline rerun): the same job in full mode, with the database resized up for the
load; `COPY` into new tables, swapped in at once. **Vectors** are cached by a hash of the text, so a reload only embeds
new text; the first full embedding goes through OpenAI's Batch API (half price).

**Checks before it writes:** row counts against the inputs, every MEP ID known, no commenter names or personal columns,
input file hashes recorded (the backend reports them in `/api/health`; a deploy refuses a database older than the
dashboard).

**Job size:** 4 vCPU, 16 GiB, 20–40 minutes per added file, paid only while it runs.

### Later: automated analysis of data already in PostgreSQL (agreed 3 Dec 2026)

Add a reusable cloud processing service alongside ingestion: Cloud Run Jobs pull data from PostgreSQL, run Python analysis,
and save derived results for MAIA and the dashboard. Cloud Scheduler starts recurring runs; an admin can also start a run
on demand. A new topic model, classifier or other analysis becomes another job/module using the same data and run records.

Process only new or changed records, with checkpoints, retries that do not duplicate results, and the input/model/code
versions recorded with each result. Keep source records intact and write to dedicated analysis tables. Record each run's
status, logs, rows processed and costs. Choose its schedule, resources and permissions when implementing it; no service is
being provisioned now. Existing approval of a dashboard version before publication still applies.

---

## 5. Part 3 · Backend (`maia-be`)

**What stays from KAI** (`6_chatbot/app/`): the whole flow.

- **Router**: one strict JSON call (`gpt-6-luna`), then plain code overrides the AI's fields (names matched against the
  member list, "which one?" when a name fits several, dates, up/down and support/criticism words).
- **Scope and gate**: one scope object, one rules table, the gate that drops anything outside the question's scope; a
  test fails if code reads a filter anywhere else. A table that can't apply a filter refuses it.
- **Retriever**: FACTS strategies, then TEXT strategies, with KAI's topic search (words + vectors + theme net + an AI
  relevance check in batches of 40).
- **Answer and verify**: `gpt-6.1-sol`, citations checked, quotes checked word for word, repairs in 12 s; plain language
  and limits first.
- The endpoints the panel calls: `/api/health`, `/api/chat/stream`, `/api/merges/<id>`, `/api/feedback`.

**What changes** (most of it is what KAI's `multi_country_plan.md` lists for a second country):

| Area | KAI (Japan) | EU |
| --- | --- | --- |
| Storage | SQLite + Chroma in the image | Postgres; `store.py` and the retriever's queries rewritten; `scope.table_sql` becomes a Postgres `WHERE` builder |
| Word search | `LIKE` over every comment | full-text search (`tsvector`) |
| Country settings | `country/jp.json` | `country/eu.json`: the Parliament, 719 MEPs, EP posts, a **multilingual** language block (24 languages) |
| Parties | one level | **two levels**: EP group + national party |
| Places | prefectures + regional blocks | **member states, each with its context** (`member_states`): when an answer concerns an MEP or a country, that country's notes go into the material (as KAI's LIMIT lines), e.g. "Germany: several cigarette factories (PMI, Reemtsma/Imperial, JTI, BAT)" |
| Platforms | 4, written into the code in about 10 places | **as rows**, read from the settings (6 now, more later: a new platform = settings + one loader) |
| "Since the election" | one election date | the 2024 EP election, or the rule removed |
| What MEPs say themselves | Diet speeches on tobacco | **their platform cards and single posts** (LinkedIn now) + plenary on tobacco |
| A named MEP's whole card | one card | **member card + platform cards**, both fetched explicitly |
| Tobacco facts | evidence | evidence + **votes** + **edge cases** |
| Comment tags | – | filters and ordering only (critical / supportive comments; specific first as quotes), never counted |
| IDs | list positions | `mep_id` |
| Answer language | English | English (quotes may show the original too) |

**Platform cards and posts get their own strategy and rules:** "what does X post about" goes to their card for the
overview and to their single posts for the specifics and quotes; a broad question about an MEP
searches member cards and platform cards and labels each source ("commenters say" / "X posts"); the stance filter, which
is about commenters, doesn't apply to them, and the rules table says so.

**Cloud Run.** 2 vCPU, 4 GiB, concurrency 10, **0 instances when idle** (the first question after a quiet spell waits
~20 s longer), up to 3, timeout 120 s, ingress internal, Direct VPC egress to the database. Question log: one JSON file
per question in a Cloud Storage bucket.

---

## 6. Part 4 · Frontend (`maia-fe`, served by the EU dashboard)

Decided 26 Nov: MAIA's frontend code has its own folder, `maia/maia-fe`, next to `maia-db`, `maia-ingest` and `maia-be` (the backend,
renamed from maia-api the same day). The EU dashboard's build copies it into the site, so it is still one site, one login and one
deploy (`eu-dashboard`).


Already live (`eu-dashboard`). What it needs:

- **nginx**: route `/api/chat/stream`, `/api/health`, `/api/merges/`, `/api/feedback` to the backend (buffering off so
  answers stream), behind the same login; Direct VPC egress to reach the internal backend.
- **The panel**: platform filter with all platforms (today it lacks LinkedIn and TikTok); EP group, national party,
  member state, committee; EU wording.
- **Admin pages** (role `eu-admin`, in the login service): *Add data* (upload), *Runs* (plans, Run, status, Go live,
  undo), *Keys* (save your ICA key).
- The backend checks the same signed login cookie (roles `eu-user` / `eu-admin`).

---

## 7. Tests and checks (from day one, all from KAI)

| Check | What it guards | Change for the EU |
| --- | --- | --- |
| Offline tests (no AI calls) | every filter on every path (leak matrix), every filter in the rules table, no filter read outside `scope.py` | EU filters, platforms as rows, platform cards' rules |
| `dashboard_check` | every number the chatbot gives equals the dashboard's | new question patterns on EU data |
| `retrieval_snapshot` | records what each question retrieves; replays and diffs | recorded on EU data; measures the binary index's recall against exact search (target ≥ 95%) |
| `check_scope.sh` | runs the above before every deploy | as it is |
| Live chat tests | quick (< $0.05) and full (~$1.50) sets of real questions | EU questions, incl. platform cards and posts, votes, edge cases |
| Ingestion tests | a check-mode run on sample files of each platform; a real run on a test MEP; the run record complete; undo | new |
| Load test | 7–10 questions at once | sized for MAIA's users |

---

## 8. Cost

Monthly, Singapore list prices, approximate (to be confirmed in Google's pricing calculator before creating anything):

| Item | Per month |
| --- | --- |
| Cloud SQL, 2 vCPU · 8 GB, always on | ~$120–130 |
| 100 GB SSD + backups | ~$25–30 |
| Backend on Cloud Run, 0 instances when idle | ~$0–5 |
| Dashboard (as now) | ~$0–5 |
| Ingestion job | ~$0.30–0.60 per added file |
| Data buckets (~60 GB) | ~$1–2 |
| **Total** | **~$150–165** (the database always on; a night-and-weekend schedule later would bring it to ~$75–95) |
| OpenAI per question | ~$0.02–0.03 |

One-off: embedding all comments, cards and LinkedIn posts with `text-embedding-3-large` through the Batch API, about **$20**, on the
**OpenAI** account. Tagging and theme labels in the add path: the admin's **ICA** key (free).

---

## 9. Decisions for you

1. **Name: MAIA** (decided 23 Nov). Repositories and services: `maia-db`, `maia-ingest`, `maia-be`.
2. **Database: Cloud SQL, always on** (decided 23 Nov; a night-and-weekend schedule can come later).
3. **Embeddings: KAI's model**, `text-embedding-3-large` at 1024 dimensions (decided 23 Nov; ~$20 once).
4. **Search over all comments: the small binary index (recommended) or themes + one member at a time.**
5. **Code: a copy of KAI, edited for the EU** (decided 24 Nov: MAIA and KAI are separate products). KAI is not touched
   and stays on SQLite + Chroma; a fix to the shared machinery is made in each where it applies.
6. **LinkedIn engagers: shown by name**, as on the dashboard (decided 23 Nov).
7. **Keep one backend instance warm?** Recommended no (it would cost ~$60–90 a month for 7 users); the price is ~20 s
   on the first question after a quiet spell.
8. **Answer language: English** (decided 23 Nov).
9. **Single LinkedIn posts: loaded too**, in `platform_posts` (decided 23 Nov).
10. **The tag counts (specific / support / criticism) on the dashboard?** Only if they are shown there too can MAIA
    report them; otherwise the tags stay filters.
11. **Country context research: done 24 Nov** by research agents, then three independent fact-checkers
    (`country_context/`: 604 facts; 476 accepted, 84 corrected and 5 re-checked from the checkers' findings, 4 unverified and 35 unknown, which MAIA doesn't use; `review.xlsx`). Political facts change
    quickly (Spain votes 29 Nov 2026, Sweden has no government yet): refresh them before loading and at least yearly.

---

## 10. Order of work

| Phase | What | Time |
| --- | --- | --- |
| 0 | Your open decisions above | – |
| 1 | `maia-db`: Cloud SQL instance, private network, users, migrations 001–00x, one restore test | 2 days |
| 2 | `maia-ingest`, loading: full load via Cloud Storage, one-MEP load, checks, the platform card builder and platform posts; the first embedding run (overnight, Batch API) | 3–4 days |
| 3 | `maia-ingest` as a service: the add path in a container (notebooks, embedding model, Chrome for cards), the pipeline's data moved to `maia-data`, the job and its trigger, run records, one run at a time, per-admin keys | 1.5–2 weeks |
| 4 | `maia-be` (a copy of KAI's code): storage moved to Postgres, `eu.json`, platforms as rows, two-level parties, member states and their context, votes, platform cards and posts, edge cases, tags as filters | 1–1.5 weeks |
| 5 | Dashboard: nginx routes, private network, panel filters, admin pages (Add data, Runs, Keys) | 3–4 days |
| 5b | Country context: the 27 country rows and the EU row researched with sources and checked (can run alongside) | 2–3 days |
| 6 | Tests: offline matrix, EU `dashboard_check`, snapshot (+ binary index recall), live chat tests, ingestion tests | 3–4 days |
| 7 | Deploy, load test, your round of questions | 2 days |
|   | **Total** | **about 5.5–6.5 weeks** |
| Later | Automated analysis service: scheduled/on-demand Cloud Run Jobs over PostgreSQL, incremental processing, versioned result tables and run monitoring (agreed 3 Dec 2026) | To scope |

## 11. Data notes to keep in mind

- **Periods run up to the latest data (rolling)**: no end date anywhere. Comments from the start of collection (late Oct
  2025; a few Instagram and LinkedIn ones earlier) up to the latest comment of each delivery; posts and weekly activity
  from 1 Jan 2026 (the dashboard's start) up to the latest post. Each update moves the end. Answers state the dates of
  what they used.
- **Facebook comments have no date of their own**: their post's date is used.
- **Tobacco evidence: "none found" and "not searched" are different answers.** Only 374 of the 719 MEPs were searched
  (12 countries, 7 committees; the `screened` table). For those 374, no evidence means **searched, none found**. For the
  other 345 it means **not searched**: MAIA must say "this MEP wasn't searched for tobacco ties", never "no ties found".
- **Small mismatches found while planning** (to check before the full load): the clustering comment files have 172 fewer
  rows than the member files, and the tag files about 19.6k more keys than kept comments.
