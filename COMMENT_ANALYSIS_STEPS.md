# Comment analysis: the steps after translation

The comment-analysis steps of the Japan project (`September 2026/Japan_VOY/IG_FB_YT_politican_analysis_v2`), copied on
17 Nov 2026 and moved here with the translated comments. Every copy reads and writes only inside this folder
(`EU_TPD_dashboard`): the notebooks and `scripts/normalize_v2.sh` refuse to run anywhere else.

## The translated comments (inputs)

| Platform | Folder in `1_social_media/` | Rows read | Usable after step 1* | MEPs |
| --- | --- | --- | --- | --- |
| Facebook | `FB_translated_comments/members_posts_translated/` (one file per MEP) | 9,749,788 | 8,997,683 | 585 |
| Instagram | `IG_translated_comments/members_posts_translated_MEP/` (one file per MEP) | 4,067,066 | 3,720,804 | 578 |
| X | `X_translated_comments/X_members_comments_translated/` (one file per MEP) | 2,382,860 | 2,324,659 | 479 |
| TikTok | `TT_translated_comments/` | 671,626 | 588,716 | 237 |
| YouTube | `YT_translated_comments/` (parts 1–3, all translated) | 873,660 (incl. 272,028 replies) | 582,770 | 87 |
| LinkedIn | `LI_translated_comments/profiles/` (one JSON per profile, translated with ICA; `scripts/linkedin_comments_to_csv.py` makes `linkedin_comments_translated.csv` from them, plus the MEPs' own post texts in `linkedin_posts_translated.csv`) | 147,263 | 131,021 | 316 |
| **All** | | | **16,345,653** | |

\* Top-level comments in the period, translated, not the MEP's own, not a repeat of the same wording under the same MEP.
LinkedIn leaves out two profiles that are not in the MEP list (emma-wiesner, pr-laurent-castillo). Facebook leaves out `unmatched_fideszeu_cleaned.csv` (2,036 comments on the Fidesz EU delegation's page, not an MEP). The
chart is `1_social_media/comment_distribution_all_platforms.png` (redraw with
`python3 -I scripts/generate_comment_distribution_graphs.py`; drawn before YouTube part 1 was finished).

Matching to MEPs uses the Parliament's `mep_id`: Instagram, TikTok and X rows carry it, YouTube gets it from
`1_social_media/all_profiles_yt_videos.csv`, and Facebook matches the MEP's full name in `1_social_media/All_MEPs/EU_Parliament_all_MEPs.csv`.

## Run order

| # | Step | Code | Writes | AI calls |
| --- | --- | --- | --- | --- |
| 1 | Clean: labels not-usable comments (emoji or link only, generic reactions, own replies, failed translations), keeps 26 Oct 2025 to 26 Oct 2026, drops duplicate comment IDs, sets aside repeated wording, matches every row to an MEP, turns like counts into whole numbers ("2,3 tūkst." = 2300), adds one reply flag (`is_top_level`) | `5_member_analysis/preprocessing/Preprocess_All_Platforms.ipynb`, `STAGE = "clean"`, one platform at a time (`RUN_PLATFORMS`), Facebook in 5 batches (`FILE_BATCH = "1/5"` … `"5/5"`, in order) | `1_social_media/cleaned_comments/` | None |
| 2 | Tag comments: kind (specific, generic support, generic criticism, other) + stance toward the MEP (+ / − / 0); first a 3,000-per-MEP sample, then the rest | `5_member_analysis/audit/tag_comments.py` (unattended, resumable, ramps the calls at once; prompt in `comment_tags.py`, tested with `tagging_test.py`). `classify_usefulness.py` is the Japan version, not used | `5_member_analysis/audit/usefulness_tags/` | `gpt-6-luna` on ICA (free), low reasoning, 40 comments a call |
| 3 | Select: drops replies, caps each MEP per platform (same share of every month and post); inside each post: specific comments first (with tags) or comments of 10+ letters first (without), then the most liked | `scripts/normalize_v2.sh` (runs `scripts/normalize_comments.py`; caps and `USE_TAGS` at the top) | `1_social_media/normalized_comments/` | None |
| 4 | Build one file per MEP and platform (`members/<member_id>_<platform>_normalised_processed.csv`) and the member index | same notebook, `STAGE = "build"` (or `STAGE=build` in the environment), one platform at a time, Facebook in 5 batches of MEPs (`FILE_BATCH`, in order) | `5_member_analysis/preprocessed/` | None |
| 5 | Cluster, label and summarise each MEP's comments; one-page cards. Trial in the notebook (`TRIAL_MODE`), full run with `5_member_analysis/clustering/run_clustering.py --chunks 14` (`--no-llm` first to check the clusters); finished MEPs with unchanged inputs are skipped | `5_member_analysis/clustering/YouTube_Comment_Clustering.ipynb` | `5_member_analysis/clustering/` | Opus 5.5 on ICA, 6 MEPs at a time |
| 6 | Counts for the cards: overall mood, and the mix of comment kinds in each theme | `5_member_analysis/audit/general_opinion_counts.py`, `theme_kinds.py` | `5_member_analysis/audit/` | None |

Then the dashboard: `2_dashboard/comment_cards.py` attaches the cards when the dashboard is built.

## Where it stands (17 Nov 2026)

- **Step 1 is done on the full data** (all five platforms, 17 Nov 21:07–22:42; free, local). Peak memory 10 GB (Instagram);
  Facebook in one go would need about 30 GB, hence the batches (each MEP is in one file, so batches give the same result:
  checked on 6 files). The untouched Japan copy is `Preprocess_All_Platforms_as_copied_from_japan.ipynb`.
- **Repeat rule changed (18 Nov):** of the copies of one wording under one MEP, the one kept is top-level where there is
  one, then the most liked (before: the first copy, so a liked copy could be dropped, and on YouTube a reply could be kept and
  then dropped by step 3). The kept comment records `repeat_copies` and `repeat_likes_total`. The rule is in
  `5_member_analysis/preprocessing/comment_repeats.py`, used by the notebook and by `scripts/redo_repeats.py`, which applies
  it to the cleaned files in minutes instead of rerunning step 1 (checked on TikTok: identical to a notebook rerun). Run it
  before step 3: `~/miniconda3/envs/profile_analysis/bin/python scripts/redo_repeats.py`. The dropped comments were checked
  in `1_social_media/cleaned_comments/dropped_comments_check.xlsx`; `preview_cleaned_comments.xlsx` there opens in Excel.
- **Distribution before the cap:** `python3 -I scripts/generate_comment_distribution_graphs.py` (reads the cleaned files) ->
  `1_social_media/comment_distribution_all_platforms.png`.
- **Step 3 is ready, not run.** Caps (comments kept per MEP per platform), from the cleaned files:

  | Platform | Usable | Kept at 50,000 | MEPs above 50,000 | Largest MEP |
  | --- | --- | --- | --- | --- |
  | Facebook | 8,997,683 | 5,744,359 | 35 | 434,332 |
  | Instagram | 3,720,804 | 2,471,499 | 18 | 462,412 |
  | X | 2,324,659 | 2,103,087 | 7 | 175,451 |
  | TikTok | 588,716 | 562,956 | 1 | 75,760 |
  | YouTube | 582,072 | 439,793 | 3 | 115,127 |

  | LinkedIn | 131,021 | 131,021 | 0 | 21,620 |

  Facebook 50,000 is decided (17 Nov). With LinkedIn (added 18 Nov): 50,000 on every platform keeps 11,452,983 of
  16,345,653; Facebook only keeps 13,092,329. **To decide:** the other platforms' caps, and whether step 2 runs (below). Tested on TikTok at 20,000: the
  trimmed MEPs kept 93–100% of their likes.
- **Step 2 started 18 Nov 11:56** (all 16.2M usable top-level comments, the per-MEP sample first). Progress:
  `tail -f 5_member_analysis/audit/usefulness_tags/run.log`; stop: `touch 5_member_analysis/audit/usefulness_tags/STOP`;
  restart with the command at the top of `tag_comments.py`. The test (`5_member_analysis/audit/tagging_test/results.xlsx`):
  low reasoning, 40 per call; 100 per call loses count; "minimal" reasoning is refused by ICA; "none" was no faster
  (ICA's time per call, ~7–18 s, is the limit, not the model's thinking) and changed 1 in 7 kinds. The ICA key is read from
  `~/.config/ica/api_key` (as the translation notebook saves it).
- **Step 2 (tags) feeds more than the cap order:** step 6 uses the tags for the cards' overall mood (specific / support /
  criticism / other over every comment) and to collapse generic themes. Without step 2 the cards have neither. Japan tagged
  583k comments at about 420 a second; all 16.2M here would be about 11 hours.
- **Steps 4 and 5 adapted (18 Nov), tested on TikTok:** the build in one go and in 2 batches gave identical files;
  clustering a 5-MEP chunk took 2 min with labels, summaries and cards, and a rerun skipped all 5 (`SKIP_DONE`). TikTok's
  normalised and member files are real (TikTok is uncapped in every option); the 5 test MEPs rerun automatically once their
  other platforms are built. EU data has no post text, so "what they post about" is inferred from the comments.
- **Adding data later (built 20 Nov):** one command takes a newly arrived file (one MEP's account on Facebook, Instagram
  or X) through every step for that MEP only, and rebuilds the dashboard; the other MEPs' results stay as they are:

      ~/miniconda3/envs/profile_analysis/bin/python scripts/add_data.py <file> --check   (shows what it would do)
      ~/miniconda3/envs/profile_analysis/bin/python scripts/add_data.py <file>           (does it, ~15-25 min)

  It finds the platform from the columns and the MEP from the file (mep_id, name column, account link in the MEP list, or
  the name in the file name; `--mep` names them), then: prepare (Facebook: comment rows only, the MEP's name filled in; a
  file of the same account, or an empty placeholder, is moved to `1_social_media/_replaced/`) -> step 1 on all of the MEP's
  files of that platform (`ONLY_FILES`, into a staging folder; then their rows in the cleaned files are swapped) -> step 3
  for the platform (deterministic: other MEPs' rows come out the same) -> step 2 for that MEP (`TAG_PLATFORMS`,
  `TAG_MEMBERS`) -> step 4 for that MEP (`ONLY_MEMBERS`) -> step 5 for that MEP (`run_clustering.py --members`) -> posts
  (the account's posts into the dashboard's post file and the account into the member list, as `<platform>_url_2` when the
  first is taken; kept in `1_social_media/added/` by `1_social_media/added_data.py`, which `make_post_files.py` and
  `make_comment_post_files.py` re-apply, so a rebuild of the post files keeps them; every post counts) -> the dashboard. Logs per step in `add_data_runs/`; after a failure, `--from-step <step>` carries on. Tested 20 Nov on an
  existing MEP: step 1 gave the same rows as the full run, the row swap left a 748k-row file byte-identical, step 4 rewrote
  the same files, step 5 skipped the finished MEP, step 2 queued only that MEP's comments. TikTok, LinkedIn and YouTube come
  as one combined file per platform and are not handled yet.
- **No date cutoff (24 Nov):** step 1 kept 26 Oct 2025 – 26 Oct 2026 until then; now every comment the files hold is used
  (`PERIOD_START` / `PERIOD_END` = None in the notebook; set them only to limit a run on purpose). The cutoff had kept out
  Facebook 4,444, Instagram 50,807, X 15,463, TikTok 21,339, LinkedIn 1,166 and YouTube 720 comments.
- **Whole platforms at once (24 Nov):** `scripts/refresh.py` redoes whole platforms after a new delivery (`--new
  x=<zip or folder>`: the old folder goes to `1_social_media/_replaced/`) or a rule change (`--platforms all`): check →
  replace → clean → cap → tag (only untagged comments) → build → cluster (only MEPs whose comments changed) → posts →
  dashboard; `--check` first; it stops if an MEP would have fewer comments than before (`--allow-fewer` to go on).
  Files marked with a `Delta` column (Yes = new) are counted from it; without one, from the comment IDs. One run at a
  time (`1_social_media/.pipeline.lock`, shared with `add_data.py`). For one MEP's file, `add_data.py` stays the way.
- **Step 5 per platform (24 Nov):** when an MEP's comments change on one platform, only that platform is clustered
  and labelled again; their other platforms keep their themes, labels and comment assignments exactly, and the summary
  is redone (one AI call). Each platform's result stores its own `input_fingerprint`; results from before 24 Nov count a
  platform as unchanged when its comment rows equal the saved `members/<id>_comments.csv`. `REDO_ALL_PLATFORMS = True`
  in the notebook's settings goes back to redoing every platform. `CLUSTER_TEST_DIR=<folder>` runs it on a copy.
  Tested on a copy (Sebastião Bugalho): X changed → Facebook and Instagram byte-identical, X relabelled; then Instagram
  changed → Facebook and X kept.
- **Themes for deltas and added data (24 Nov, `THEME_UPDATE = "assign"`, the default):** on a changed platform, comments
  seen before keep their theme; a new comment joins its nearest existing theme when its similarity to the theme's centre
  is at least `ASSIGN_SIMILARITY = 0.35` (calibrated on 60 MEPs, 143k held-out comments: 90% of comments that belong to a
  theme are that close). The existing themes keep their labels and examples; counts and shares are updated. New comments
  that fit no theme are clustered among themselves: a group of `MIN_NEW_THEME = 30` or more becomes a new theme, numbered
  after the existing ones (e.g. `x-8`) and the only thing sent to the labelling AI; smaller groups wait unthemed and are
  tried again with the next data. If more than `RECLUSTER_SHARE = 0.5` of the platform's comments are new, that platform
  is clustered from scratch instead. `THEME_UPDATE=recluster` (environment or settings) always clusters a changed platform
  from scratch. Each platform's `update` in `members/<id>.json` records what happened (new, to existing themes, new
  themes, waiting, themes gone). Tested on copies (Tomislav Sokol, AI stubbed): +300 X comments -> 227 to existing themes,
  1 new theme, 20 waiting, no old comment moved, Facebook/Instagram identical; a second delta retried the 20 and numbered
  the next theme `x-9`; a delta that was 50.1% new re-clustered X and kept the other platforms' labels.
- **Order note:** step 2 needs step 3's output (its kept comments), so the real order is 1 -> 3 -> 2 -> 4 -> 5.
- **Still Japan-specific:** step 2's prompt and step 5's labelling prompts describe Japanese members of parliament; the
  generic-reaction word lists in step 1 cover English and Japanese only.
- **Keys:** step 2 reads `ICA_API_KEY` or `OPENAI_API_KEY` from the shell (or a `.env` here); step 5 asks for the ICA key once.

## The MEPs' own posts (X; 25 Nov 2026)

Not comments: the MEPs' own posts, translated, delivered per account (`<handle>__MEP.csv`, with `mep_id`, `text`,
`translated_comment` = the post's English, reactions / comments / views). One command takes a delivery to the dashboard:

```
~/miniconda3/envs/profile_analysis/bin/python scripts/add_posts.py x deliveries/X_members_post_texts_translated.zip   # --check first
```

- **merge** (`1_social_media/own_posts.py`): into `1_social_media/X_posts_translated/x_posts_translated.csv`, by post_id. New posts
  added, known posts updated (a delivery that lost a text keeps the old one), nothing deleted unless `--replace`; every delivery
  logged in `deliveries.jsonl`. Re-reading the same delivery changes nothing.
- **posts**: the dashboard counts EVERY X post (`make_comment_post_files.py` lays the post file over the posts known from comments,
  which only showed posts that got comments: 104,648 of 141,314), with real reactions and comments.
- **topics** (`5_member_analysis/post_topics/post_topics.py`): what they post about, the comment themes' method (local embeddings,
  k-means + merge, labels on ICA), only for MEPs whose posts changed; new posts join the topics they fit, only new topics are
  labelled (`--recluster` redoes all). Posts with no words (links, mentions, emoji only) count, but get no topic.
- **dashboard**: the X card on the MEP's card ("X: what they post about": topics, most-reacted posts, posts mentioning tobacco), the
  LinkedIn card's layout without engagers (X gives none); and MAIA's platform cards (`export_platform_cards.py`, X next to LinkedIn).
- MAIA: maia-ingest loads the X posts into `platform_posts` (the MEP's own words, searchable and quotable) and the X cards; the
  command for the changed MEPs is printed at the end.

## The Commissioners (10 Dec 2026)

The 27 Commissioners (2_dashboard/data/commissioners.csv, mep_id 990001-990027) go through the same steps as the MEPs and get the
same cards; the MEPs' files, numbers, themes and cards stay as they are, and MAIA leaves them out (maia-ingest reads MEPs only)
until it takes them. Their deliveries live in deliveries/commissioners/. From the project folder:

```sh
PY=~/miniconda3/envs/profile_analysis/bin/python
# LinkedIn (processed JSONs): their posts into the LinkedIn post file, who engages, and the comments as a delivery
$PY 1_social_media/commissioner_linkedin.py deliveries/commissioners/linkedin_<date> --check     # then without --check
python3 1_social_media/linkedin_tobacco_scan.py deliveries/commissioners/linkedin_<date>         # tobacco engagers (free, no AI)
# Facebook, Instagram, TikTok, YouTube comments -> the MEPs' formats (deliveries/commissioners/comments_<date>/)
$PY 1_social_media/commissioner_comments.py --check                                              # then without --check
# X (one zip, posts and comments, not translated: translated here on ICA, free) -> both deliveries, then add_posts.py x and add_data.py
$PY 1_social_media/commissioner_x.py --check                                                     # then without --check
# all of them through steps 1-6 (only these members; ICA, free)
$PY scripts/add_data.py deliveries/commissioners/comments_<date>/*/*.csv deliveries/commissioners/linkedin_<date>/comments/linkedin_comments_translated.csv --check
```

- Every account is found by its link in commissioners.csv (a second account in `<platform>_url_2`); one the list doesn't give
  stops the run. Instagram: the account is the posts' author (the file name); the collector's profile_username is unreliable.
- They are members of the comment analysis (commissioners.member_rows: party = national party, "political group" = European
  Commission); the card prompts name their role ("Member of the European Commission (…)") in place of the MEP's.
- The dashboard shows their cards and LinkedIn only in a build with their posts (config.json commissioner_posts, or
  `bash hosting/commissioners_pod.sh` on this Mac).
