"""The EU chatbot plan as diagrams, in the style of KAI's (6_chatbot/kai_data_structure, chatbot_how_it_works):
  eu_chatbot_data_structure.excalidraw / .png   part 1, the database: what is in it, keys, counts, how things join
  eu_chatbot_how_it_works.excalidraw / .png     the four parts, the local paths into the database, one question on GCP
Run:  ~/miniconda3/envs/profile_analysis/bin/python docs/diagrams/make_diagrams.py   (numbers as of 23 Nov 2026; see
docs/chatbot_plan.md). The .excalidraw files open in Excalidraw (or the VS Code extension) for editing; the PNGs are previews.
"""
from pathlib import Path

from excalidraw_kit import BLUE, GREEN, GREY, INK, ORANGE, PURPLE, RED, VIOLET, Drawing

HERE = Path(__file__).resolve().parent
K, B, N, O = BLUE, GREY, VIOLET, ORANGE   # key line, body line, new, note
PARTS = [  # the four parts: (title, colour, what it is)
    ("PART 1 · DATABASE (maia-db)", PURPLE,
     "Cloud SQL for PostgreSQL 17 + pgvector: Google looks after backups and patches · 2 vCPU, 8 GB, always on, sized "
     "for ≤7 users · private network · the API reads it with a read-only user"),
    ("PART 2 · INGESTION (maia-ingest)", BLUE,
     "a service (Cloud Run job): an admin uploads a file, checks the plan, presses Run; the add path runs in the cloud "
     "with that admin's ICA key, loads the database, and a new dashboard version waits for Go live"),
    ("PART 3 · BACKEND (maia-be)", ORANGE,
     "a copy of KAI's code (router → scope → retriever → gate → answer → source check), edited for the EU, on Postgres · Cloud Run, internal "
     "only, 0 instances when idle"),
    ("PART 4 · FRONTEND: maia-fe (served by the EU dashboard)", VIOLET,
     "already live: nginx + Auth0 login + the chat panel · admin pages: Add data, Runs, Keys · the repository you have "
     "now (EU_TPD_dashboard/hosting)"),
]


def data_structure():
    d = Drawing()
    d.text(30, 22, "MAIA data structure (plan): PART 1, the database (maia-db, Cloud SQL)", 32, INK, True)
    d.lines(30, 72, 2330, [("Rule, as KAI: things you SEARCH BY MEANING or by words and cite → tables with a vector and a full-text "
                            "column. Things you LOOK UP, COUNT or FILTER exactly → plain tables. One Postgres 17 + pgvector on Cloud "
                            "SQL (managed): filled by PART 2 (maia-ingest), read by PART 3 (maia-be, read-only); PART 4 (the "
                            "dashboard) never touches it directly.", GREY, False)], 17)

    # ---- left: searched by meaning and words
    d.text(30, 128, "Searched by meaning and by words", 24, BLUE, True)
    x, w, y = 40, 860, 182
    y = d.lines(x, y, w, [("Every searched record = id + text (the English text is embedded) + vector (1,024 numbers, stored as "
                           "halfvec) + full-text column + labels. Labels are never searched by meaning: they filter (WHERE …).",
                           GREY, False)]) + 14
    y += d.box(x, y, w, "cards (member cards)", "19,355 points", [
        ("1 record = 1 point from a member card (member_cards.jsonl, dashboard build)", B, False),
        ("keys: mep_id · card_id · theme_key", K, False),
        ("profile 719 · overview 684 · themes 8,023 (top 5 per platform) · posts about 3,279 · loved for 1,945 · "
         "criticised for 1,989 · per platform 2,259 · evidence 430 · plenary 27", B, False),
        ("labels: platform · stance · share_pct · side · strength · evidence_type · date · source_url · post_url · "
         "low_confidence", B, False),
        ("a named MEP's \"whole card\" = their member card + their platform cards (both fetched)", O, False),
        ("same rows also as facts: evidence, themes (card_id), member_summaries", O, False)], BLUE) + 16
    y += d.box(x, y, w, "platform_cards (new)", "~1,300 points", [
        ("1 record = 1 point from an MEP's card for one platform with their own posts", B, False),
        ("keys: mep_id · platform · card_id", K, False),
        ("what they post about · who engages · tobacco on that platform · top posts", B, False),
        ("LinkedIn first (~330 cards, from the processed LinkedIn data); more platforms later, as rows", B, False),
        ("its own search strategy and rules: the stance filter (about commenters) doesn't apply to it", O, False)],
        VIOLET, dashed=True, title_color=VIOLET) + 16
    y += d.box(x, y, w, "platform_posts (new)", "24,542 posts", [
        ("1 record = 1 of the MEP's own posts (LinkedIn: 331 MEPs, the only platform with their own words so far)", B, False),
        ("keys: mep_id · platform · post_id", K, False),
        ("date · post_url · original + English text · comments", B, False),
        ("\"what did X post about Y\": searched by words and meaning within the MEP, quoted; the card gives the overview", O, False)],
        VIOLET, dashed=True, title_color=VIOLET) + 16
    y += d.box(x, y, w, "comments", "11,459,585 comments", [
        ("1 record = 1 translated comment, preprocessed (cleaned, kept after the cap), with its theme (from the clustering) and "
         "its tags (from the tagging: an AI reads each comment for its kind and stance)", B, False),
        ("keys: comment_key (= the tags' key) · mep_id · theme_key", K, False),
        ("where: platform (6) · post_id · post_date", B, False),
        ("when: comment date (Facebook: the post's date) · weight: likes · repeat_copies", B, False),
        ("theme: cluster_id · label · stance", B, False),
        ("tags: kind S/P/C/O · stance +/−/0: only to filter and order comments (critical ones, specific first), never counted "
         "(the dashboard's mood comes from the themes)", B, False),
        ("text: English + original (24 languages) · no commenter names or IDs", B, False),
        ("search by words: tsvector (English), GIN index", B, False),
        ("search by meaning: small binary index over all (bit 1024, HNSW, ~1.5 GB in memory) → nearest ~400 "
         "re-checked with the full vectors on disk (~23 GB)", B, False),
        ("Facebook 5.75M · Instagram 2.47M · X 2.10M · TikTok 563k · YouTube 440k · LinkedIn 131k", B, False)], RED) + 16
    y += d.box(x, y, w, "search settings (stored in ingest_runs, checked at start)", "", [
        ("embed model text-embedding-3-large · 1,024 dims · the same model for the build and every question", B, False),
        ("vectors cached by a hash of the text: a reload only embeds new text · input hashes per load", B, False),
        ("the API refuses to start if the model or dimensions differ, or the database is older than the dashboard", B, False)],
        GREY, title_size=17) + 20
    left_bottom = y

    # ---- right: facts
    d.text(960, 128, "Facts: looked up, counted, filtered exactly", 24, PURPLE, True)
    cols, cw = [970, 1440, 1910], 450
    ys = []
    for cx, head in zip(cols, ["WHO", "TOBACCO · VOTES · HAND-CHECKED", "POSTS · COMMENTS · BUILD"]):
        d.text(cx, 182, head, 15, PURPLE, True)
        ys.append(212)

    def add(col, title, count, items, color=INK, dashed=False, title_color=INK):
        ys[col] += d.box(cols[col], ys[col], cw, title, count, items, color, dashed, title_color) + 16

    add(0, "members", "719", [
        ("key: mep_id (the Parliament's number)", K, False),
        ("name · EP group · national party · member state · committees · leadership post / level · age · gender · "
         "bio summary · tobacco_category · photo", B, False),
        ("never loaded: email · phone · assistants (in the MEP list)", RED, False)])
    add(0, "member_states (new)", "27 + EU", [
        ("key: member_state", K, False),
        ("as KAI has for Japan: parliament · government · elections · languages · national parties (local names, EP group) "
         "· tobacco bodies · tobacco regions (factories, growing) · product words · searched for tobacco ties (12 of 27)", B, False),
        ("+ its tobacco laws (smoke-free, excise vs the EU minimum, flavours, e-cigarettes, pouches, advertising), dated, sourced", B, False),
        ("+ an EU row: how EU law and national law relate (the directive written into national law, room to go further)", B, False),
        ("its notes go into answers about that country's MEPs", O, False)], VIOLET, True, VIOLET)
    add(0, "member_accounts", "per account", [
        ("key: mep_id · platform", K, False),
        ("url · first or second account (url_2) · added later (1_social_media/added/)", B, False)])
    add(0, "platform_stats", "719 × 6", [
        ("key: mep_id · platform · period", K, False),
        ("followers · posts · reactions (whole period, first and last 3 months)", B, False)])
    add(0, "committees", "per MEP", [
        ("key: mep_id · committee", K, False),
        ("role (chair · vice-chair · member · substitute)", B, False)])
    add(0, "linkedin_audience", "330 MEPs", [
        ("key: mep_id", K, False),
        ("industries · seniority · organisations among the engagers (totals)", B, False),
        ("+ the named engagers, shown as on the dashboard", O, False)])

    add(1, "evidence", "430 (163 MEPs)", [
        ("key: mep_id · evidence_id → cards", K, False),
        ("side (industry 369 · control 61) · strength (some · strong) · type (16) · date · document · source_url · "
         "seat_category", B, False)])
    add(1, "plenary", "27", [
        ("key: mep_id · evidence_id → cards", K, False),
        ("plenary speech summaries on tobacco · side", B, False)])
    add(1, "votes (new)", "32 votes · 16,188", [
        ("key: vote_id · mep_id", K, False),
        ("file · date · position (for · against · abstain · absent), 512 MEPs", B, False)], VIOLET, True, VIOLET)
    add(1, "screened", "374", [
        ("key: mep_id", K, False),
        ("the 374 MEPs searched for tobacco ties (12 countries · 7 committees)", B, False),
        ("no evidence for one of them = searched, none found; for the other 345 = not searched (MAIA says so)", O, False)])
    add(1, "earlier_term", "115", [
        ("key: mep_id", K, False),
        ("records from the previous term (context, already counted)", B, False)])
    add(1, "edge_cases (new, by hand)", "by hand", [
        ("key: case_id · mep_id (empty = not one MEP)", K, False),
        ("applies to: MEP / EP group / national party / member state / topic", B, False),
        ("match_terms: words that bring it up (English + other languages)", B, False),
        ("note: the hand-checked fact or rule, citable", B, False),
        ("source_url · checked_by · checked_on · status (active / retired)", B, False),
        ("from edge_cases.csv, loaded by ingestion; fetched by exact match (MEP in scope or match_terms in the question), "
         "through the gate · KAI's diagram proposes it too; not built there yet", N, False)], VIOLET, True, VIOLET)

    add(2, "posts", "~394k", [
        ("key: mep_id · platform · post_id", K, False),
        ("date · url · reactions · comments (no text; LinkedIn's is in platform_posts)", B, False)])
    add(2, "weekly_activity", "58,774", [
        ("key: mep_id · platform · week", K, False),
        ("posts · reactions per week (from 1 Jan 2026)", B, False)])
    add(2, "themes", "21,090", [
        ("key: theme_key = mep_id : platform : cluster_id · card_id", K, False),
        ("label · description · stance · share · comments · cohesion · example; the top 5 per platform are also card points", B, False),
        ("from the clustering, not the tagging: each MEP's comments on a platform grouped by meaning, then named by an AI", O, False)])
    add(2, "member_summaries", "684", [
        ("key: mep_id", K, False),
        ("posts about · loved for · criticised for · caveats · mood %", B, False)])
    add(2, "comment_repeats", "", [
        ("key: comment_key", K, False),
        ("the copies set aside as repeats in preprocessing (\"+n similar\")", B, False)])
    add(2, "ingest_runs · schema_migrations", "", [
        ("one record per run: who uploaded, who pressed Run with whose ICA key, what changed where (files, tables, MEP, "
         "dashboard version), status · input hashes · which migrations ran", B, False),
        ("/api/health reports them: the deploy refuses stale data", O, False)])
    bottom = max(max(ys) + 4, left_bottom)
    d.rect(20, 165, 900, bottom - 165, BLUE)
    d.rect(950, 165, 1430, bottom - 165, PURPLE)

    # ---- bottom
    y = bottom + 26
    d.box(20, y, 1160, "How things join (always on IDs, never on names)", "", [
        ("mep_id (the Parliament's number): every table · the one key for \"who\" (not list positions like m000)", B, False),
        ("member_id (dainius-zalimas-256807): the comment analysis files; it ends in the mep_id, so it maps once", B, False),
        ("theme_key = mep_id : platform : cluster_id: themes ↔ card theme points ↔ comments", B, False),
        ("comment_key = sha256(original + English)[:24]: comments ↔ their tags ↔ the vector cache", B, False),
        ("evidence_id / card_id: a fact row ↔ its card", B, False)], INK)
    d.box(1200, y, 1180, "Compared with KAI", "", [
        ("one Postgres (Cloud SQL, managed) instead of Chroma + SQLite · loaded by its own service, not baked into the image", B, False),
        ("sized for ≤7 users: 2 vCPU, 8 GB, always on · automatic backups + point-in-time restore · answers in English", B, False),
        ("11.46M comments (63× Japan) · about 35–40 GB", B, False),
        ("platforms as rows (6 now, more later) · two-level parties (EP group + national party)", B, False),
        ("kept out: MEP emails, phones and assistants · commenter names and IDs", B, False),
        ("users: maia_admin (migrations) · maia_ingest (writes, part 2) · maia_read (part 3: read-only)", B, False)], GREEN,
        title_color=GREEN)
    return d


def how_it_works():
    d = Drawing()
    # ---- IDs
    d.box(20, 50, 330, "IDs: to match members", "", [
        ("mep_id = 256807", BLUE, True), ("the Parliament's number: every table, both cards, the dashboard, the API", BLUE, False),
        ("member_id = dainius-zalimas-256807", RED, True), ("the comment analysis files; it ends in the mep_id, so it maps once", RED, False),
        ("comment_key = hash of original + English (= the tags' key) · theme_key = mep_id : platform : cluster_id", GREY, False),
        ("Embeddings: OpenAI text-embedding-3-large, 1,024 dims, for the load AND every question", INK, True),
        ("check_scope.sh runs before every deploy", INK, True),
        ("Country settings: app/country/eu.json", GREY, False)], INK, title_size=20)

    # ---- part 2: cards and facts
    d.text(385, 14, "PART 2 · INGESTION (maia-ingest), a Cloud Run job: cards and facts → database", 24, BLUE, True)
    d.rect(370, 50, 1330, 400, BLUE)
    d.centred_box(520, 80, 250, 95, "Member cards", "member_cards.jsonl (dashboard build)")
    d.centred_box(520, 200, 250, 95, "Platform cards + posts (new)", "a card per MEP per platform + their single posts (LinkedIn: 24,542)")
    d.centred_box(520, 320, 250, 110, "Facts (no embeddings)", "MEPs · member states · accounts · stats · posts · weekly · evidence · votes · themes · summaries")
    d.centred_box(860, 80, 290, 215, "Text points", "1 record each: profile · overview · top themes · posts about · loved / criticised · evidence · plenary · platform cards: posts about · who engages · tobacco · top posts · each platform post")
    d.centred_box(1180, 120, 240, 130, "Embed", "text-embedding-3-large · Batch API · cached by text hash")
    d.centred_box(1520, 80, 300, 350, "Load (maia-ingest)", "cards + facts · full: files → Cloud Storage → COPY into Cloud SQL, swapped in at once · one MEP: one transaction · checks: row counts, IDs, no personal columns")
    d.arrow([(645, 127), (715, 140)]); d.arrow([(645, 247), (715, 230)])
    d.arrow([(1005, 187), (1060, 187)]); d.arrow([(1300, 185), (1370, 185)])
    d.arrow([(645, 405), (1370, 405)])
    d.rect(715, 312, 290, 78, VIOLET, dashed=True)
    d.text(860, 322, "Edge cases (by hand)", 17, VIOLET, True, "center")
    d.text(860, 347, "edge_cases.csv → table edge_cases", 14, GREY, False, "center")
    d.arrow([(1005, 351), (1370, 351)], VIOLET)

    # ---- part 1: the database
    d.text(1755, 14, "PART 1 · DATABASE (maia-db), GCP: Cloud SQL", 24, PURPLE, True)
    pg_h = d.box(1740, 50, 960, "Cloud SQL for PostgreSQL 17 + pgvector (Singapore, private IP)", "35–40 GB", [
        ("searched (vector + full-text): member cards 19,355 · platform cards ~1,300 + posts 24,542 (LinkedIn) · comments 11.46M", GREY, False),
        ("facts: members 719 · accounts · stats · posts ~394k · weekly 58,774 · themes 21,090 · evidence 430 · plenary 27 · "
         "votes 16,188 · screened 374 · summaries 684 · repeats · edge_cases (by hand)", GREY, False),
        ("users: maia_admin (numbered migrations) · maia_ingest (writes) · maia_read (the API, read-only)", BLUE, False),
        ("automatic daily backups (7 kept) + point-in-time restore · patches by Google · one restore tested", ORANGE, False),
        ("2 vCPU · 8 GB · 100 GB SSD · always on · ~$150 a month", GREY, False)],
        PURPLE, title_color=PURPLE)
    d.arrow([(1670, 50 + pg_h / 2), (1740, 50 + pg_h / 2)], BLUE)

    # ---- GCP: one question (drawn apart, then moved below part 2)
    g = Drawing()
    # ---- GCP: one question, across parts 4, 3 and 1
    g.text(35, 470, "GCP: one question (Cloud Run)", 24, GREEN, True)
    fy, fb = 535, 1172   # sub-frames: top and bottom
    g.rect(35, fy, 445, fb - fy, VIOLET, dashed=True)
    g.frame_title(50, fy + 10, "PART 4 · FRONTEND: maia-fe, served by the EU dashboard", "Cloud Run · public · login · admin pages", VIOLET)
    g.rect(495, fy, 800, fb - fy, ORANGE, dashed=True)
    g.frame_title(510, fy + 10, "PART 3 · BACKEND (maia-be)", "Cloud Run · internal only · 0 instances when idle", ORANGE)
    g.rect(1310, fy, 380, fb - fy, PURPLE, dashed=True)
    g.frame_title(1325, fy + 10, "PART 1 · DATABASE", "Cloud SQL, private network", PURPLE)

    # part 4
    g.centred_box(150, 615, 170, 60, "Query", "")
    g.centred_box(150, 725, 200, 95, "Login", "nginx + Auth0 (eu-user · eu-admin)", VIOLET)
    g.centred_box(150, 875, 150, 100, "User", "", INK, 22, shape="ellipse")
    g.arrow([(150, 875), (150, 820)], VIOLET); g.arrow([(150, 725), (150, 675)], VIOLET)
    g.centred_box(360, 995, 210, 165, "Panel filters", "EP group · national party · member state · committee · platform (all) · stance · period · member chip (opt-in)")
    # part 3
    g.centred_box(620, 605, 200, 130, "① Router", "", ORANGE, 20, shape="diamond")
    g.centred_box(860, 610, 210, 120, "Scope", "who · platforms · period · stance · sources · built once (scope.py)")
    g.centred_box(1135, 605, 250, 150, "② Retriever", "", ORANGE, 22, shape="diamond")
    g.centred_box(860, 780, 200, 85, "Embed query", "same model as the load")
    g.centred_box(1135, 790, 220, 85, "Gate", "drops anything outside the scope")
    g.centred_box(1135, 910, 220, 130, "③ LLM", "", ORANGE, 22, shape="diamond")
    g.centred_box(1135, 1075, 250, 82, "Source check (LLM)", "fixes or lists unsupported claims", ORANGE)
    g.centred_box(725, 905, 300, 165, "Answer", "limits first, plain words · summary + main points · \"Where this comes from\" table · source-check note · \"Understood as …\" (admins only)")
    g.centred_box(725, 1090, 250, 75, "Question log", "Cloud Storage bucket, read by the Admin view")
    # part 1
    g.centred_box(1500, 610, 345, 200, "Postgres (read-only)", "facts: exact SQL · words: full-text · meaning: binary index → re-check · member + platform cards · platform posts · themes · votes · edge cases")
    g.lines(1330, 830, 345, [("the dashboard (public, login) → the API (internal only, 2 vCPU · 4 GiB, 0 instances when idle, up to 3) → "
                              "Cloud SQL (private network)", GREY, False)], 14)
    # arrows
    g.arrow([(235, 645), (520, 670)])
    g.arrow([(720, 670), (755, 670)]); g.arrow([(965, 670), (1010, 678)])
    g.arrow([(920, 610), (960, 588), (1440, 588), (1465, 610)])
    g.text(1090, 566, "who → mep_ids (SQL)", 14, GREY)
    g.arrow([(1260, 680), (1327, 695)], both=True)
    g.arrow([(910, 780), (1060, 717)])
    g.arrow([(1135, 755), (1135, 790)]); g.arrow([(1135, 875), (1135, 910)])
    g.arrow([(1135, 1040), (1135, 1075)], ORANGE)
    g.arrow([(1030, 975), (875, 970)]); g.arrow([(1010, 1115), (875, 1045)], ORANGE)
    g.arrow([(575, 965), (225, 930)])
    g.arrow([(725, 1070), (725, 1090)])
    g.arrow([(465, 1045), (487, 1045), (487, 775), (800, 733)])

    by = 1200
    hs = [g.box(40, by, 395, "① Router (gpt-6-luna, one call)", "", [
        ("reads the question + recent turns; returns question type · who (names, \"the group leader\", \"those MEPs\") · "
         "filters · table · topic words", GREY, False),
        ("names matched by SQL among the 719, accents and all; never guessed: \"which one?\" when unclear", GREY, False),
        ("EU: EP group + national party · member states · platforms as rows · eu.json word lists", ORANGE, False)], ORANGE,
        title_size=17)]
    hs.append(g.box(455, by, 395, "Scope (scope.py)", "", [
        ("one object per question, merged once from: panel ticks (win) · member chip (opt-in) · router · the conversation", GREY, False),
        ("used by every fetcher and the gate; becomes the Postgres WHERE; shown to admins as \"Understood as\"", GREY, False),
        ("a table that can't apply a filter refuses it", ORANGE, False)], INK, title_size=17))
    hs.append(g.box(870, by, 395, "② Retriever: a strategy per question", "", [
        ("count / rank → SQL, exact totals · named MEP → their whole card (member card + platform cards)", GREY, False),
        ("topic → words (full-text) + meaning (binary index) + themes, then an AI relevance check (≤ 3,000)", GREY, False),
        ("what MEPs post about → their platform card + single posts (LinkedIn now) + plenary on tobacco · votes → the votes table (new)", VIOLET, False),
        ("comments: the tags filter and order them (critical, specific first), never counted", GREY, False),
        ("edge cases → hand-checked notes for the MEPs or words in scope (new)", VIOLET, False),
        ("member states → the country context of the MEPs in scope (new)", VIOLET, False),
        ("other → closest points, ≤ 2 per theme", GREY, False)], ORANGE, title_size=17))
    hs.append(g.box(1285, by, 395, "③ Answer (gpt-6.1-sol) + checks", "", [
        ("in English · only from the material · limits in the first sentence · plain words", GREY, False),
        ("summary + main points, ~250–350 words · no statistics unless asked", GREY, False),
        ("quotes checked word for word (code), in the original language too", GREY, False),
        ("source check (gpt-6-luna) fixes or lists unsupported claims", GREY, False)], ORANGE, title_size=17))
    bottom = by + max(hs) + 22
    g.rect(20, 505, 1680, bottom - 505, GREEN)

    g.shift(0)
    for e in g.els:
        e["id"] = f"g{e['id']}"
    d.els += g.els
    gcp_bottom = bottom

    # ---- part 2: comments (laid out as KAI's comments path)
    d.text(1755, 392, "PART 2 · INGESTION (maia-ingest), a Cloud Run job: comments", 24, RED, True)
    d.rect(1740, 430, 960, gcp_bottom - 430, RED)
    d.centred_box(1980, 470, 380, 125, "Preprocessed, translated comments", "maia-data: members/<id>_comments.csv, 1 file per MEP (684): cleaned, capped, tagged (kind, stance), each with its theme")
    d.centred_box(1980, 640, 380, 105, "Split", "1 record = 1 comment · comment_key · member_id → mep_id")
    d.centred_box(1980, 790, 380, 120, "Checks", "rows = the member files · every mep_id known · no commenter names or IDs")
    d.centred_box(2470, 790, 340, 130, "Embed", "text-embedding-3-large · Batch API · cached by text hash · ~$20 once, cents per new MEP")
    d.centred_box(2470, 970, 340, 130, "Load: comments (maia-ingest)", "+ full-text (GIN) + small binary index (HNSW) · one MEP = one transaction")
    d.arrow([(1980, 595), (1980, 640)]); d.arrow([(1980, 745), (1980, 790)])
    d.arrow([(2170, 850), (2300, 855)]); d.arrow([(2470, 920), (2470, 970)])
    d.arrow([(2470, 1100), (2470, 1125), (2660, 1125), (2660, 410), (2520, 410), (2520, 50 + pg_h + 4)], RED)
    d.lines(1780, 945, 470, [("metadata: platform, post, date, likes, theme, stance, kind · no commenter names or IDs", RED, False)])
    d.box(1780, gcp_bottom - 250, 880, "Adding a file, as a service (any admin)", "", [
        ("1  upload on the dashboard's Add data page → maia-inbox", GREY, False),
        ("2  the job runs in check mode: the plan (platform, MEP, rows, files it replaces) on the Runs page; nothing written", GREY, False),
        ("3  an admin presses Run: clean → cap → tag → cluster → posts → platform card → load that MEP → dashboard rebuilt, "
         "with that admin's ICA key", GREY, False),
        ("4  the new dashboard version waits with no traffic until an admin presses Go live", GREY, False),
        ("one record per run (who, whose key, what changed where) · one run at a time · replaced files kept for undo", RED, False)],
        RED, title_color=RED, title_size=17)

    # ---- the four parts, above everything
    top = Drawing()
    top.text(30, 22, "MAIA, the EU chatbot (plan): how it works, in four parts", 32, INK, True)
    hs = [top.box(20 + i * 680, 80, 660, title, "", [(text, GREY, False)], color, title_color=color, title_size=19)
          for i, (title, color, text) in enumerate(PARTS)]
    d.shift(80 + max(hs) + 45)
    for e in top.els:
        e["id"] = f"t{e['id']}"
    d.els = top.els + d.els
    return d


if __name__ == "__main__":
    for name, make in (("eu_chatbot_data_structure", data_structure), ("eu_chatbot_how_it_works", how_it_works)):
        d = make()
        d.save(HERE / f"{name}.excalidraw")
        d.png(HERE / f"{name}.png")
        print(name, len(d.els), "elements")
