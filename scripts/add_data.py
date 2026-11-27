"""Adds one newly arrived comment file (one MEP's account on Facebook, Instagram or X) and takes it through the pipeline to the
dashboard for that MEP only: the other MEPs' results stay as they are.

  cd "/Users/urtepuodziunaite/Desktop/November 2026/EU_TPD_dashboard"
  ~/miniconda3/envs/profile_analysis/bin/python scripts/add_data.py ~/Downloads/dainius.zalimas.csv

  --check            only show what it would do (nothing is written)
  --mep 256807       the MEP (mep_id or full name), when the file's account link and name don't find them
  --from-step tag    carry on from a step after a failure (the steps before it are kept as they are)
  --keep-unverified  Facebook: keep rows marked unverified_no_post_evidence (dropped by default)
  --yes              don't ask before starting

Steps (each one's output is in add_data_runs/<time>_<member_id>_<platform>/<step>.log):
  prepare    checks the columns, finds the MEP; Facebook: comment rows only, the MEP's name filled in. Saves the file into the
             platform's input folder; a file it replaces (same account) is moved to 1_social_media/_replaced/<time>/ first
  clean      step 1 for all of this MEP's files on the platform (an extra account is cleaned with the first, as repeats are
             counted per MEP), into the run folder; then the MEP's rows in the cleaned files are replaced with them
  cap        step 3 for the platform (Facebook ~6 min; deterministic, so every other MEP's rows come out the same)
  tag        step 2 for this MEP's comments only (gpt-6-luna on ICA, free)
  build      step 4 for this MEP: their member file, and the member index
  cluster    step 5 for this MEP: themes, labels, summary and card (local embeddings + claude-opus-5-5 on ICA, free)
  posts      the account's posts into the dashboard's post file (posts, reactions, weekly activity; every post counts), and the
             account into the member list when it isn't there (as <platform>_url_2 if the first is taken). Kept in
             1_social_media/added/ (1_social_media/added_data.py), so a rebuild of the post files keeps them
  dashboard  the dashboard rebuilt into hosting/site/, and MAIA's card files (member_cards.jsonl, platform_cards.jsonl); then it prints the deploy command
TikTok, LinkedIn and YouTube arrive as one combined file per platform: not handled here yet.
"""
from __future__ import annotations

import argparse
import atexit
import os
import re
import shutil
import subprocess
import sys
import time
import unicodedata
from datetime import datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "1_social_media"))
import added_data  # noqa: E402  (accounts and posts added later)
PY = sys.executable
SOCIAL = ROOT / "1_social_media"
CLEANED = SOCIAL / "cleaned_comments"
PREPROCESS_NB = ROOT / "5_member_analysis" / "preprocessing" / "Preprocess_All_Platforms.ipynb"
MEMBER_INDEX = ROOT / "5_member_analysis" / "preprocessed" / "member_index_normalised_processed.csv"
MEMBERS_DIR = ROOT / "5_member_analysis" / "preprocessed" / "members"
CLUSTERING = ROOT / "5_member_analysis" / "clustering"
TAGS = ROOT / "5_member_analysis" / "audit" / "usefulness_tags"
MEP_LIST = SOCIAL / "All_MEPs" / "EU_Parliament_all_MEPs_enriched.csv"
SITE = ROOT / "hosting" / "site"
RUNS = ROOT / "add_data_runs"
READ = dict(dtype=str, keep_default_na=False, encoding="utf-8-sig")
CHUNK = 300_000
STEPS = ["prepare", "clean", "cap", "tag", "build", "cluster", "posts", "dashboard"]

# The columns step 1 reads from each platform's input files (Preprocess_All_Platforms.ipynb, the loaders), and where they go.
PLATFORMS = {
    "facebook": {"folder": SOCIAL / "FB_translated_comments" / "members_posts_translated", "pattern": "*.csv",
                 "columns": ["Full name (English)", "group_source_url", "fixed_post_id", "source_url", "post_created_at_utc",
                             "text", "translated_comment", "reaction_count", "number_of_replies"]},
    "instagram": {"folder": SOCIAL / "IG_translated_comments" / "members_posts_translated_MEP", "pattern": "*_comments.csv",
                  "columns": ["text", "translated_comment", "post_id", "post_url", "mep_id", "comment_id", "parent_comment_id",
                              "is_reply", "author", "username", "author_id", "profile_url", "timestamp", "likes",
                              "export_updated_at", "post_timestamp", "post_username"]},
    "x": {"folder": SOCIAL / "X_translated_comments" / "X_members_comments_translated", "pattern": "*.csv",
          "columns": ["mep_id", "source_url", "post_id", "post_url", "comment_id", "parent_comment_id", "comment_level",
                      "comment_created_at_utc", "text", "comment_author_id", "comment_author_username", "is_author_reply",
                      "reactions_total", "replies_total", "collected_at_utc", "translated_comment"]},
}
# The column step 1 matches each comment to its MEP by (filled in by prepare, so a file without it can still be added)
MEMBER_KEY = {"facebook": "Full name (English)", "instagram": "mep_id", "x": "mep_id"}
DEPLOY = ('AUTH0_DOMAIN=trustlogin.eu.auth0.com AUTH0_CLIENT_ID=oVFvahKoHSrQuEfH1d4jMuUtiYmuoS1Q VERSION={version} '
          'caffeinate -i bash hosting/deploy_cloudrun.sh')


def say(text=""):
    print(text, flush=True)


def stop(text):
    say(f"\nSTOPPED: {text}")
    sys.exit(1)


def name_key(value):
    """Step 1's Facebook name rule (normalize_name in the notebook): NFKC, casefold, letters and digits only."""
    return "".join(ch for ch in unicodedata.normalize("NFKC", str(value)).casefold() if ch.isalnum())


def folded_words(value):
    """Words without accents, for finding a name in a file name or account link ("dainius.zalimas" -> {dainius, zalimas})."""
    plain = unicodedata.normalize("NFKD", str(value)).encode("ascii", "ignore").decode().casefold()
    return {w for w in re.split(r"[^a-z0-9]+", plain) if len(w) > 1}


def url_key(value):
    v = str(value).strip().casefold().split("?")[0].rstrip("/")
    return re.sub(r"^(https?://)?(www\.|m\.|mobile\.)?", "", v)


def handle(value):
    """The account's name in a link or a bare username ("https://www.instagram.com/abc/" and "abc" -> "abc"); Facebook's
    profile.php?id=... links keep their id."""
    v = str(value).strip().casefold().rstrip("/")
    if "profile.php" in v:
        return v.rsplit("/", 1)[-1]
    m = re.match(r"(?:[a-z]{2}\.)?linkedin\.com/(?:in|company)/([^/]+)", url_key(v))   # a page inside a LinkedIn profile -> the profile
    if m:
        return m.group(1)
    return url_key(v).rsplit("/", 1)[-1]


# ---------------------------------------------------------------------------------------------------------------------------
# What the file is and whose it is
def platform_of(columns, path):
    cols = set(columns)
    if {"Full name (English)", "fixed_post_id", "group_source_url"} <= cols:
        platform = "facebook"
    elif {"post_username", "timestamp", "likes"} <= cols:
        platform = "instagram"
    elif {"comment_author_username", "reactions_total"} <= cols:
        platform = "x"
    else:
        stop(f"{path.name}: can't tell the platform from its columns (Facebook, Instagram and X are handled; TikTok, LinkedIn "
             f"and YouTube come as one combined file and aren't yet). Columns: {sorted(cols)[:25]}")
    missing = [c for c in PLATFORMS[platform]["columns"] if c not in cols and c != MEMBER_KEY[platform]]
    if missing:
        stop(f"{path.name} looks like {platform} but lacks columns step 1 needs: {missing}")
    return platform


def mep_table():
    meps = pd.read_csv(MEP_LIST, **READ)
    ids = pd.read_csv(MEMBER_INDEX, usecols=["member_id"], **READ)["member_id"]
    by_mep = {m.rsplit("-", 1)[1]: m for m in ids}   # member_id = <name slug>-<mep_id>
    meps["member_id"] = meps["mep_id"].map(by_mep).fillna("")
    return meps


def find_mep(meps, platform, frame, path, asked):
    """The MEP, from (in order): --mep, the file's own MEP column (mep_id on Instagram and X, the name on Facebook) when it is
    filled, the account link in the MEP list, then the words of the file name / account link against the MEP names. Anything
    unclear stops."""
    found = {}
    if asked:
        hit = meps[(meps["mep_id"] == asked.strip()) | (meps["full_name"].map(name_key) == name_key(asked))]
        if len(hit) != 1:
            stop(f"--mep {asked!r} matches {len(hit)} MEPs in {MEP_LIST.name}")
        found["--mep"] = hit.iloc[0]["mep_id"]
    key = MEMBER_KEY[platform]
    values = sorted(set(frame[key]) - {""}) if key in frame.columns else []
    if len(values) > 1:
        stop(f"{path.name}: the {key} column holds several MEPs {values[:5]}; one file must be one MEP's account")
    if values and platform == "facebook":
        hit = meps[meps["full_name"].map(name_key) == name_key(values[0])]
        if len(hit) == 1:
            found["the file's name column"] = hit.iloc[0]["mep_id"]
    elif values:
        if values[0] not in set(meps["mep_id"]):
            stop(f"{path.name}: mep_id {values[0]} is not in {MEP_LIST.name}")
        found["the file's mep_id"] = values[0]
    link_column = {"facebook": "group_source_url", "instagram": "post_username", "x": "source_url"}[platform]
    links = sorted(set(frame[link_column]) - {""})
    account = links[0] if len(links) == 1 else ""
    if not found:   # the account link in the MEP list, then the names
        url_columns = [c for c in meps.columns if c.startswith(platform if platform != "x" else "x_") and c.endswith(("url", "url_2"))]
        if account:
            hit = meps[meps[url_columns].map(lambda u: bool(u) and handle(u) == handle(account)).any(axis=1)]
            if len(hit) == 1:
                found["the account link in the MEP list"] = hit.iloc[0]["mep_id"]
    if not found:
        words = folded_words(path.stem) | folded_words(handle(account))
        hit = meps[meps["full_name"].map(lambda n: folded_words(n) <= words if folded_words(n) else False)]
        if len(hit) == 1:
            found["the name in the file name / account link"] = hit.iloc[0]["mep_id"]
    if not found:
        stop(f"couldn't tell whose account {path.name} is ({account or 'no account link'}). Name the MEP: --mep <mep_id or full name>")
    if len(set(found.values())) > 1:
        stop("the file points to different MEPs: " + "; ".join(f"{how}: {mep}" for how, mep in found.items()))
    mep_id = next(iter(found.values()))
    row = meps[meps["mep_id"] == mep_id].iloc[0]
    if not row["member_id"]:
        stop(f"MEP {mep_id} is not in the member index ({MEMBER_INDEX.name})")
    return row, ", ".join(found), account


# ---------------------------------------------------------------------------------------------------------------------------
# prepare: the file as step 1 reads it, in its platform's folder
def prepared(platform, frame, mep, keep_unverified):
    """The rows step 1 should read, what was left out (for the plan), and whether the file had to change. The same on every
    platform: only comment rows (a record_type column, as the collector's exports have), no rows marked
    unverified_no_post_evidence, and the MEP filled in where step 1 looks for them (MEMBER_KEY)."""
    notes = []
    if "record_type" in frame.columns:
        other = frame["record_type"] != "comment"
        if other.any():
            notes.append(f"{int(other.sum()):,} rows that aren't comments left out ({frame.loc[other, 'record_type'].value_counts().to_dict()})")
        frame = frame[~other]
    if "Validated" in frame.columns and not keep_unverified:
        unverified = frame["Validated"] == "unverified_no_post_evidence"
        if unverified.any():
            notes.append(f"{int(unverified.sum()):,} comments marked unverified_no_post_evidence left out (--keep-unverified keeps them)")
        frame = frame[~unverified]
    key, value = MEMBER_KEY[platform], (mep["full_name"] if platform == "facebook" else mep["mep_id"])
    filled = key not in frame.columns or (frame[key] != value).any()
    if filled:
        if platform != "facebook":   # Facebook's name is always written as the MEP list has it, so it isn't worth a note
            notes.append(f"{key} filled in as {value} (step 1 matches comments to MEPs by it)")
        frame = frame.copy()
        frame[key] = value
    return frame, notes, bool(notes) or filled


def member_files(platform, mep):
    """This MEP's input files on the platform (the name column or mep_id of each file's first row; an empty Facebook file by its
    name, "<full name>_cleaned.csv", a placeholder where nothing was collected)."""
    spec, out = PLATFORMS[platform], []
    for path in sorted(spec["folder"].glob(spec["pattern"])):
        if path.name.startswith("unmatched_"):
            continue
        column = "Full name (English)" if platform == "facebook" else "mep_id"
        try:
            first = pd.read_csv(path, nrows=1, usecols=[column], **READ)
        except (ValueError, pd.errors.EmptyDataError):
            continue
        if not len(first):
            if platform == "facebook" and name_key(path.name.removesuffix("_cleaned.csv")) == name_key(mep["full_name"]):
                out.append(path)
            continue
        value = first[column].iloc[0]
        if (name_key(value) == name_key(mep["full_name"])) if platform == "facebook" else (value == mep["mep_id"]):
            out.append(path)
    return out


def account_of(platform, path):
    column = {"facebook": "group_source_url", "instagram": "post_username", "x": "source_url"}[platform]
    first = pd.read_csv(path, nrows=50, usecols=[column], **READ)[column]
    first = first[first != ""]
    return handle(first.iloc[0]) if len(first) else ""


def destination(platform, mep, account, source, existing):
    """Where the file goes: over the file of the same account (or an empty placeholder), else a new name in the folder's naming."""
    for path in existing:
        if (account and account_of(platform, path) == handle(account)) or not len(pd.read_csv(path, nrows=1, **READ)):
            return path, path
    folder = PLATFORMS[platform]["folder"]
    name_part = re.sub(r"[^A-Za-z0-9._-]+", "_", handle(account) if account else source.stem)
    if platform == "facebook":
        name = f"{mep['full_name']}_cleaned.csv" if not existing else f"{mep['full_name']}_{name_part}_cleaned.csv"
    elif platform == "instagram":
        name = f"{name_part}_comments.csv"
    else:
        name = f"mep_{mep['mep_id']}_{name_part}_post_comments.csv"
    if (folder / name).exists() and folder / name not in existing:
        stop(f"{folder / name} exists and belongs to another MEP")
    return folder / name, None


# ---------------------------------------------------------------------------------------------------------------------------
def run(step, run_dir, command, env=None, cwd=ROOT):
    """A pipeline script as a subprocess; its output goes to <run_dir>/<step>.log. Stops on a failure, with the log's end."""
    log = run_dir / f"{step}.log"
    start = time.time()
    with open(log, "a", encoding="utf-8") as fh:
        fh.write(f"\n$ {' '.join(map(str, command))}\n")
        fh.flush()
        result = subprocess.run(command, cwd=cwd, env={**os.environ, **(env or {})}, stdout=fh, stderr=subprocess.STDOUT)
    minutes = (time.time() - start) / 60
    if result.returncode != 0:
        tail = log.read_text(encoding="utf-8", errors="replace").splitlines()[-15:]
        say("\n".join("     | " + line for line in tail))
        stop(f"{step} failed (exit {result.returncode}) after {minutes:.1f} min. Log: {log}\n"
             f"Fix it, then carry on with: --from-step {step}")
    return minutes


def replace_member_rows(target, staged, member_id):
    """The cleaned file without this MEP's rows, plus the staged ones (in the target's column order); then swapped in."""
    header = pd.read_csv(target, nrows=0, **READ).columns.tolist()
    new = pd.read_csv(staged, **READ)
    if set(new.columns) != set(header):
        stop(f"{staged.name} has other columns than {target.name}: {sorted(set(new.columns) ^ set(header))}")
    if (new["member_id"] != member_id).any():
        stop(f"{staged.name} holds rows of other MEPs: {sorted(set(new['member_id']) - {member_id})[:5]}")
    tmp, removed, first = target.with_name(target.name + ".tmp"), 0, True
    with open(tmp, "w", encoding="utf-8-sig", newline="") as out:
        for chunk in pd.read_csv(target, chunksize=CHUNK, **READ):
            mine = chunk["member_id"] == member_id
            removed += int(mine.sum())
            chunk.loc[~mine, header].to_csv(out, header=first, index=False)
            first = False
        new[header].to_csv(out, header=first, index=False)
    os.replace(tmp, target)
    return removed, len(new)


def unfinished_note(since):
    """The MEPs step 5 left without a summary or a label after its own retry (5_member_analysis/clustering/unfinished.json, written by
    run_clustering.py), when this run wrote it: said at the end of a run, so it can't pass unnoticed. "" when there are none."""
    path = CLUSTERING / "unfinished.json"
    if not path.exists() or path.stat().st_mtime < since:
        return ""
    import json
    members = json.loads(path.read_text(encoding="utf-8"))["members"]
    return (f"\nWARNING: {len(members)} MEP(s) still without a summary or a theme label after a retry (an AI call failed): "
            f"{', '.join(members)}. Their cards are incomplete. Run them again, then the dashboard step:\n"
            f"  {PY} 5_member_analysis/clustering/run_clustering.py --members {','.join(members)}")


def next_version():
    tags = subprocess.run(["git", "tag", "-l", "v*"], cwd=ROOT, capture_output=True, text=True).stdout.split()
    parsed = sorted(tuple(int(x) for x in t[1:].split(".")) for t in tags if re.fullmatch(r"v\d+(\.\d+){1,2}", t))
    if not parsed:
        return "v1.1"
    major, minor = parsed[-1][0], parsed[-1][1]
    return f"v{major}.{minor + 1}"


# ---------------------------------------------------------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter,
                                 epilog=__doc__.split("\n", 2)[2])
    ap.add_argument("file", type=Path)
    ap.add_argument("--check", action="store_true", help="only show what it would do")
    ap.add_argument("--mep", help="the MEP: mep_id or full name")
    ap.add_argument("--from-step", choices=STEPS, default="prepare")
    ap.add_argument("--keep-unverified", action="store_true")
    ap.add_argument("--yes", action="store_true")
    a = ap.parse_args()
    source = a.file.expanduser().resolve()
    if not source.is_file():
        stop(f"no file {source}")

    # ---- what it is, whose it is, what will happen
    frame = pd.read_csv(source, **READ)
    platform = platform_of(frame.columns, source)
    mep, how, account = find_mep(mep_table(), platform, frame, source, a.mep)
    member_id = mep["member_id"]
    rows, notes, changed = prepared(platform, frame, mep, a.keep_unverified)
    existing = member_files(platform, mep)
    dest, replaces = destination(platform, mep, account, source, existing)
    to_clean = sorted({*existing, dest}, key=str)
    listed = [mep[c] for c in mep.index if c.startswith(platform if platform != "x" else "x_") and c.endswith(("url", "url_2")) and mep[c]]
    say(f"File      {source}  ({len(frame):,} rows)")
    say(f"Platform  {platform}")
    say(f"MEP       {mep['full_name']}  (mep_id {mep['mep_id']}, {member_id}; found by {how})")
    say(f"Account   {account or '?'}" + ("" if not listed or any(handle(u) == handle(account) for u in listed)
                                         else f"   (the member list has {', '.join(listed)}: this one is added as the second)"))
    say(f"Comments  {len(rows):,} go to step 1" + "".join(f"\n          {n}" for n in notes))
    say(f"Saved as  {dest.relative_to(ROOT)}" + ("  (there from the earlier run)" if a.from_step != "prepare" else
                                                  "  (replaces the file of the same account, or an empty one; the old one goes to 1_social_media/_replaced/)"
                                                  if replaces else "  (new)"))
    others = [p.name for p in existing if p != dest]
    if others:
        say(f"Also      this MEP's other {platform} file(s), cleaned with it: {', '.join(others)}")
    say(f"Steps     {' -> '.join(STEPS[STEPS.index(a.from_step):])}  (about 15-25 min; ICA calls only in tag and cluster, free)")
    if a.check:
        say("\n--check: nothing was written.")
        return
    if (TAGS / "STOP").exists():
        stop(f"{TAGS / 'STOP'} exists (a stop request for the tagging run): delete it if no tagging run is going, then run again")
    if not ((Path.home() / ".config" / "ica" / "api_key").is_file() or os.getenv("ICA_API_KEY")):
        stop("no ICA key: step 5 reads ~/.config/ica/api_key (or ICA_API_KEY)")
    if not a.yes and input("\nStart? [y/N] ").strip().lower() not in ("y", "yes"):
        say("Not started.")
        return
    lock = SOCIAL / ".pipeline.lock"   # shared with scripts/refresh.py: one pipeline run at a time
    if lock.exists():
        stop(f"another run holds {lock} (pid {lock.read_text().strip()}); if none is running, delete the file")
    lock.write_text(str(os.getpid()))
    atexit.register(lambda: lock.unlink(missing_ok=True))

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    run_dir = RUNS / f"{stamp}_{member_id}_{platform}"
    run_dir.mkdir(parents=True, exist_ok=True)
    todo = STEPS[STEPS.index(a.from_step):]
    started = time.time()
    say(f"\nRun folder: {run_dir.relative_to(ROOT)}")

    if "prepare" in todo:
        if replaces:
            moved = SOCIAL / "_replaced" / stamp
            moved.mkdir(parents=True, exist_ok=True)
            shutil.move(str(dest), moved / dest.name)
            say(f"prepare   old file moved to {(moved / dest.name).relative_to(ROOT)}")
        if changed:
            rows.to_csv(dest, index=False, encoding="utf-8-sig")
        else:   # nothing to change: the file as it came
            shutil.copy2(source, dest)
        say(f"prepare   saved {len(rows):,} rows to {dest.relative_to(ROOT)}")

    if "clean" in todo:
        staged = run_dir / "cleaned"
        minutes = run("clean", run_dir, [PY, ROOT / "scripts" / "run_notebook.py", PREPROCESS_NB],
                      env={"STAGE": "clean", "RUN_PLATFORMS": platform, "ONLY_FILES": "|".join(p.name for p in to_clean),
                           "CLEAN_OUT_DIR": str(staged)})
        say(f"clean     step 1 on {len(to_clean)} file(s) ({minutes:.1f} min); replacing the MEP's rows in the cleaned files ...")
        for kind in ("cleaned", "not_usable"):
            target = CLEANED / f"{platform}_comments_{kind}.csv"
            removed, added = replace_member_rows(target, staged / target.name, member_id)
            say(f"          {target.name}: {removed:,} old rows of this MEP out, {added:,} in")

    if "cap" in todo:
        minutes = run("cap", run_dir, ["bash", ROOT / "scripts" / "normalize_v2.sh", platform])
        say(f"cap       step 3 for {platform} ({minutes:.1f} min)")

    if "tag" in todo:
        before = sum(1 for _ in open(TAGS / f"{platform}.csv", encoding="utf-8")) if (TAGS / f"{platform}.csv").exists() else 0
        minutes = run("tag", run_dir, [PY, ROOT / "5_member_analysis" / "audit" / "tag_comments.py"],
                      env={"TAG_PLATFORMS": platform, "TAG_MEMBERS": member_id})
        after = sum(1 for _ in open(TAGS / f"{platform}.csv", encoding="utf-8"))
        say(f"tag       step 2: {after - before:,} comments tagged ({minutes:.1f} min)")

    if "build" in todo:
        minutes = run("build", run_dir, [PY, ROOT / "scripts" / "run_notebook.py", PREPROCESS_NB],
                      env={"STAGE": "build", "RUN_PLATFORMS": platform, "ONLY_MEMBERS": member_id})
        built = MEMBERS_DIR / f"{member_id}_{platform}_normalised_processed.csv"
        size = len(pd.read_csv(built, usecols=[0], **READ)) if built.exists() else 0
        say(f"build     step 4: {built.name} with {size:,} comments ({minutes:.1f} min)")

    if "cluster" in todo:
        for name in ("clusters.csv", "member_analysis.csv"):   # rewritten whole by step 5: a copy, just in case
            if (CLUSTERING / name).exists():
                shutil.copy2(CLUSTERING / name, run_dir / f"before_{name}")
        card_json = CLUSTERING / "members" / f"{member_id}.json"
        before = card_json.stat().st_mtime if card_json.exists() else 0
        minutes = run("cluster", run_dir, [PY, CLUSTERING / "run_clustering.py", "--members", member_id])
        log = (run_dir / "cluster.log").read_text(encoding="utf-8", errors="replace")
        unchanged = "finished already (SKIP_DONE)" in log   # the same file added again: step 5 rightly keeps the earlier results
        if not unchanged and (not card_json.exists() or card_json.stat().st_mtime <= before):
            why = "fewer than 30 usable comments" if "fewer than" in log and member_id in log else "see the log"
            stop(f"step 5 didn't produce new results for {member_id} ({why}): {run_dir / 'cluster.log'}")
        if unchanged:
            say(f"cluster   step 5: this MEP's comments are the same as last time, so their themes and card are kept ({minutes:.1f} min)")
        else:
            themes = pd.read_csv(CLUSTERING / "clusters.csv", usecols=["member_id", "platform"], **READ)
            mine = themes[themes["member_id"] == member_id]["platform"].value_counts().to_dict()
            say(f"cluster   step 5: themes per platform {mine}; card {CLUSTERING.relative_to(ROOT)}/cards/{member_id}_card.pdf ({minutes:.1f} min)")

    if "posts" in todo:
        posts = added_data.posts_from_comments(platform, source, mep, a.keep_unverified)
        url = posts[0]["source_url"] if posts else (account if platform != "instagram" else f"https://www.instagram.com/{account}/")
        added_data.save_added(mep["mep_id"], platform, url, posts, source.name)
        changes = added_data.apply_accounts()
        out_n, in_n = added_data.apply_posts(platform)
        dates = sorted(p["post_created_at_utc"][:10] for p in posts if p["post_created_at_utc"])
        say(f"posts     {in_n:,} posts of {url} ({dates[0]} to {dates[-1]}) into {added_data.POST_FILES[platform].name}"
            + (f", in place of {out_n:,} earlier rows" if out_n else "") if dates else f"posts     no posts found in {source.name}")
        for line in changes:
            say(f"          member list: {line}")

    if "dashboard" in todo:
        minutes = 0
        # the site, then MAIA's card files from it (member_cards.jsonl, platform_cards.jsonl): they read people.json
        for script in ("build_map.py", "export_for_chroma.py", "export_platform_cards.py"):
            minutes += run("dashboard", run_dir, ["python3", script], cwd=ROOT / "2_dashboard")
        say(f"dashboard rebuilt into {SITE.relative_to(ROOT)}/, MAIA's card files in 2_dashboard/output/chroma/ ({minutes:.1f} min)")

    note = unfinished_note(started)
    if note:
        say(note)
    say(f"\nDone in {(time.time() - started) / 60:.0f} min. Logs: {run_dir.relative_to(ROOT)}/")
    say(f"Card: {CLUSTERING / 'cards' / f'{member_id}_card.pdf'}")
    say("Put it live (the dashboard code is unchanged, so only the data goes up):")
    say(f'  cd "{ROOT}"')
    say("  " + DEPLOY.format(version=next_version()))


if __name__ == "__main__":
    main()
