"""Adds newly arrived comment files, from any of the six platforms, and takes them through the pipeline to the dashboard for the
MEPs they hold only: the other MEPs' results stay as they are (5 Dec 2026: one flow for all six; it was Facebook / Instagram / X only).

  cd "/Users/urtepuodziunaite/Desktop/November 2026/EU_TPD_dashboard"
  ~/miniconda3/envs/profile_analysis/bin/python scripts/add_data.py deliveries/dainius.zalimas.csv
  ~/miniconda3/envs/profile_analysis/bin/python scripts/add_data.py deliveries/tiktok_new.csv deliveries/youtube_part_05.csv --check

  --check            show the plan (per MEP: rows new, updated, unchanged, kept), write nothing
  --mep 256807       a one-account file's MEP (mep_id or full name), when its account link and name don't find them
  --from-step tag    carry on from a step after a failure (the steps before it are kept as they are)
  --keep-unverified  Facebook: keep rows marked unverified_no_post_evidence (dropped by default)
  --yes              don't ask before starting

What a file is: Facebook, Instagram and X arrive one account per file (its MEP found from --mep, the file's MEP column, the account
link in the MEP list, then the names); TikTok, LinkedIn and YouTube arrive as combined files, each row carrying its MEP (its mep_id;
YouTube: its video's MEP). A row whose MEP isn't known stops everything, with the list: nothing is dropped or guessed.
How it goes in (scripts/deliveries.py): merged into the MEP's or account's file, never overwriting what the delivery doesn't hold:
by post + comment id; Facebook (no comment ids) by post: a delivered post's comments replace that post's, every other post is kept.
Both accounts of an MEP with two are kept (the user's decision, 5 Dec 2026; country_context/edge_cases.csv notes them).

Steps (each one's output is in add_data_runs/<time>_<platforms>/<step>.log):
  prepare    the merged files written; a file it replaces goes to 1_social_media/_replaced/<time>/ first
  clean      step 1 for the affected MEPs' files on each platform, into the run folder; then their rows in the cleaned files are
             replaced with them
  cap        step 3 for each platform (Facebook ~6 min; deterministic, so every other MEP's rows come out the same)
  tag        step 2 for the affected MEPs' comments only (gpt-6-luna on ICA, free)
  build      step 4 for them: their member files, and the member index
  cluster    step 5 for them: themes, labels, summary and card (local embeddings + claude-opus-5-5 on ICA, free)
  posts      Facebook / Instagram / X: each account's posts (from its merged file) into the dashboard's post file, and the account
             into the member list when it isn't there. TikTok / LinkedIn / YouTube own posts arrive through scripts/add_posts.py
  dashboard  the dashboard rebuilt into hosting/site/, and MAIA's card files; then it prints the deploy and database commands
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
import commissioners  # noqa: E402  (the Commissioners as members, 10 Dec 2026: their comments go the same way as an MEP's)
sys.path.insert(0, str(ROOT / "scripts"))
import deliveries as D  # noqa: E402  (the platforms, how a row finds its MEP, the merge)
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
PLATFORMS.update({   # one file per MEP (scripts/split_per_mep.py, 4 Dec 2026); the columns: the notebook's loaders (cell 5)
    "tiktok": {"folder": SOCIAL / "TT_translated_comments" / "members", "pattern": "*.csv",
               "columns": ["comment", "translated_text", "post_id", "post_url", "video_author_username", "video_author_profile_url",
                           "mep_id", "comment_id", "parent_comment_id", "reply_to_comment_id", "published_at", "like_count",
                           "reported_reply_count", "author_id", "username", "display_name", "last_collected_at"]},
    "linkedin": {"folder": SOCIAL / "LI_translated_comments" / "members", "pattern": "*.csv",
                 "columns": ["mep_id", "profile_url", "post_id", "post_url", "post_created_at_utc", "comment_id", "parent_comment_id",
                             "is_reply", "comment_created_at_utc", "text", "translated_comment", "likes", "reported_replies_count",
                             "author_username", "is_author_reply"]},
    "youtube": {"folder": SOCIAL / "YT_translated_comments" / "members", "pattern": "*.csv",
                "columns": ["comment", "translated_text", "source_file", "source_author", "is_reply", "source_profile_url", "comment_id",
                            "video_id", "parent_comment_id", "comment_published_at", "comment_updated_at", "like_count",
                            "video_published_at", "author_channel_id", "author", "scraped_at"]},
})
# The column step 1 matches each comment to its MEP by (filled in by prepare, so a file without it can still be added)
MEMBER_KEY = {"facebook": "Full name (English)", "instagram": "mep_id", "x": "mep_id", "tiktok": "mep_id", "linkedin": "mep_id",
              "youtube": None}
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
    elif {"video_author_username", "comment_id"} <= cols:
        platform = "tiktok"
    elif {"profile_url", "comment_id", "is_author_reply"} <= cols:
        platform = "linkedin"
    elif {"video_id", "comment_id", "comment_published_at"} <= cols:
        platform = "youtube"
    else:
        stop(f"{path.name}: can't tell the platform from its columns (Facebook, Instagram, X, TikTok, LinkedIn or YouTube). "
             f"Columns: {sorted(cols)[:25]}")
    missing = [c for c in PLATFORMS[platform]["columns"] if c not in cols and c != MEMBER_KEY.get(platform)]
    if missing:
        stop(f"{path.name} looks like {platform} but lacks columns step 1 needs: {missing}")
    return platform


def mep_table():
    """The members: the MEP list, and the Commissioners (1_social_media/commissioners.py; ids 990001 on). A Commissioner's
    member_id is known before their first build (the notebook's rule, commissioners.member_rows), an MEP's from the member index."""
    meps = pd.read_csv(MEP_LIST, **READ)
    ids = pd.read_csv(MEMBER_INDEX, usecols=["member_id"], **READ)["member_id"]
    by_mep = {m.rsplit("-", 1)[1]: m for m in ids}   # member_id = <name slug>-<mep_id>
    meps["member_id"] = meps["mep_id"].map(by_mep).fillna("")
    com = pd.DataFrame(commissioners.member_rows())
    return pd.concat([meps, com[[c for c in com.columns if c in meps.columns or c == "member_id"]]], ignore_index=True).fillna("")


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
    last = parsed[-1] + (0,) * (3 - len(parsed[-1]))   # releases go up by patch (the user's rule, 2 Dec 2026): v1.5.3 -> v1.5.4
    return f"v{last[0]}.{last[1]}.{last[2] + 1}"


# ---------------------------------------------------------------------------------------------------------------------------
def replace_members_rows(target, staged, member_ids):
    """The cleaned file without these MEPs' rows, plus the staged ones (in the target's column order); then swapped in."""
    member_ids = set(member_ids)
    header = pd.read_csv(target, nrows=0, **READ).columns.tolist()
    new = pd.read_csv(staged, **READ)
    if set(new.columns) != set(header):
        stop(f"{staged.name} has other columns than {target.name}: {sorted(set(new.columns) ^ set(header))}")
    if not new["member_id"].isin(member_ids).all():
        stop(f"{staged.name} holds rows of other MEPs: {sorted(set(new['member_id']) - member_ids)[:5]}")
    tmp, removed, first = target.with_name(target.name + ".tmp"), 0, True
    with open(tmp, "w", encoding="utf-8-sig", newline="") as out:
        for chunk in pd.read_csv(target, chunksize=CHUNK, **READ):
            mine = chunk["member_id"].isin(member_ids)
            removed += int(mine.sum())
            chunk.loc[~mine, header].to_csv(out, header=first, index=False)
            first = False
        new[header].to_csv(out, header=first, index=False)
    os.replace(tmp, target)
    return removed, len(new)


def units_of(source, meps, asked, keep_unverified):
    """A delivery file -> its units: one per account (Facebook, Instagram, X) or per MEP (TikTok, LinkedIn, YouTube), each with the
    rows it brings and the file they go into."""
    frame = pd.read_csv(source, **READ)
    platform = platform_of(frame.columns, source)
    if D.PLATFORMS[platform]["unit"] == "account":
        mep, how, account = find_mep(meps, platform, frame, source, asked)
        rows, notes, _ = prepared(platform, frame, mep, keep_unverified)
        existing = member_files(platform, mep)
        dest, _ = destination(platform, mep, account, source, existing)
        return [{"platform": platform, "mep": mep, "path": dest, "rows": rows, "notes": notes, "account": account, "how": how,
                 "source": source, "others": [p for p in existing if p != dest]}]
    if asked:
        stop(f"--mep is for a one-account file; the rows of {source.name} ({platform}) carry their own MEP")
    try:
        owner = D.owners(platform, frame)
    except D.DeliveryError as e:
        stop(f"{source.name}: {e}")
    out = []
    for mep_id, rows in frame.groupby(owner, sort=True):
        mep = meps[meps["mep_id"] == mep_id].iloc[0]
        out.append({"platform": platform, "mep": mep, "path": D.member_file(platform, mep_id), "rows": rows.reset_index(drop=True),
                    "notes": [], "account": "", "how": "its video's MEP" if platform == "youtube" else "each row's mep_id",
                    "source": source, "others": []})
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter,
                                 epilog=__doc__.split("\n", 2)[2])
    ap.add_argument("files", type=Path, nargs="+")
    ap.add_argument("--check", action="store_true", help="only show the plan")
    ap.add_argument("--mep", help="a one-account file's MEP: mep_id or full name")
    ap.add_argument("--from-step", choices=STEPS, default="prepare")
    ap.add_argument("--keep-unverified", action="store_true")
    ap.add_argument("--yes", action="store_true")
    a = ap.parse_args()
    sources = [f.expanduser().resolve() for f in a.files]
    for f in sources:
        if not f.is_file():
            stop(f"no file {f}")
    if a.mep and len(sources) > 1:
        stop("--mep names one file's MEP: give one file with it")

    # ---- what each file is, whose rows it holds, and what merging it changes (nothing written yet)
    meps = mep_table()
    units = [u for source in sources for u in units_of(source, meps, a.mep, a.keep_unverified)]
    seen = {}
    for u in units:
        if u["path"] in seen:
            stop(f"{u['source'].name} and {seen[u['path']]} both go into {u['path'].name}: give them in two runs, or one file")
        seen[u["path"]] = u["source"].name
        if not u["mep"]["member_id"]:
            stop(f"MEP {u['mep']['mep_id']} ({u['mep']['full_name']}) is not in the member index ({MEMBER_INDEX.name})")
        stored = pd.read_csv(u["path"], **READ) if u["path"].exists() else pd.DataFrame()
        try:
            u["merged"], u["counts"] = D.merge(u["platform"], stored, u["rows"], required=set(PLATFORMS[u["platform"]]["columns"]))
        except D.DeliveryError as e:
            stop(f"{u['source'].name} -> {u['mep']['full_name']}: {e}")
        u["new_file"] = not u["path"].exists()
    say(f"Files     {', '.join(s.name for s in sources)}")
    say(f"Plan      {len(units)} file(s) to merge, {len({u['mep']['mep_id'] for u in units})} MEP(s):")
    for u in units:
        c = u["counts"]
        what = (f"posts: {c['posts_new']:,} new, {c['posts_changed']:,} with changed comments (replaced), {c['posts_unchanged']:,} "
                f"unchanged, {c['posts_kept']:,} kept"
                if "posts_new" in c else f"comments: {c['new']:,} new, {c['updated']:,} updated, {c['unchanged']:,} unchanged, {c['kept']:,} kept")
        say(f"  {u['platform']:9} {u['mep']['full_name']} ({u['mep']['mep_id']}; by {u['how']})"
            + (f", account {u['account']}" if u["account"] else "") + f"\n            {u['path'].relative_to(ROOT)}"
            + ("  (new)" if u["new_file"] else "") + f"\n            {what}"
            + (f"; {c['repeated_in_delivery']:,} exact repeats in the delivery kept once" if c["repeated_in_delivery"] else "")
            + (f"; columns the delivery lacks, left empty: {', '.join(c['filled_empty'][:6])}" if c["filled_empty"] else "")
            + "".join(f"\n            {n}" for n in u["notes"]))
        if u["others"]:
            say(f"            this MEP's other {u['platform']} file(s), cleaned with it: {', '.join(p.name for p in u['others'])}")
    say(f"Steps     {' -> '.join(STEPS[STEPS.index(a.from_step):])}  (about 15-25 min per platform; ICA calls only in tag and cluster, free)")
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
    try:   # created only if absent, in one step (checking and then writing let two runs both start)
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        stop(f"another run holds {lock} (pid {lock.read_text().strip()}); if none is running, delete the file")
    os.write(fd, str(os.getpid()).encode())
    os.close(fd)
    atexit.register(lambda: lock.unlink(missing_ok=True))

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    platforms = sorted({u["platform"] for u in units})
    run_dir = RUNS / f"{stamp}_{'_'.join(platforms)}"
    run_dir.mkdir(parents=True, exist_ok=True)
    todo = STEPS[STEPS.index(a.from_step):]
    started = time.time()
    say(f"\nRun folder: {run_dir.relative_to(ROOT)}")

    if "prepare" in todo:
        for u in units:
            if u["path"].exists():
                moved = SOCIAL / "_replaced" / stamp / u["platform"]
                moved.mkdir(parents=True, exist_ok=True)
                shutil.copy2(u["path"], moved / u["path"].name)
            u["path"].parent.mkdir(parents=True, exist_ok=True)
            tmp = u["path"].with_name(u["path"].name + ".tmp")
            u["merged"].to_csv(tmp, index=False, encoding="utf-8-sig")
            os.replace(tmp, u["path"])
            say(f"prepare   {u['path'].relative_to(ROOT)}: {len(u['merged']):,} rows" + ("" if u["new_file"] else " (the old file is in 1_social_media/_replaced/)"))

    member_ids = sorted({u["mep"]["member_id"] for u in units})
    for platform in platforms:
        mine = [u for u in units if u["platform"] == platform]
        ids = sorted({u["mep"]["member_id"] for u in mine})
        to_clean = sorted({u["path"] for u in mine} | {p for u in mine for p in u["others"]}, key=str)
        if "clean" in todo:
            staged = run_dir / "cleaned" / platform
            minutes = run("clean", run_dir, [PY, ROOT / "scripts" / "run_notebook.py", PREPROCESS_NB],
                          env={"YT_PROJECT_DIR": str(ROOT), "STAGE": "clean", "RUN_PLATFORMS": platform, "ONLY_FILES": "|".join(p.name for p in to_clean),
                               "CLEAN_OUT_DIR": str(staged)})
            say(f"clean     {platform}: step 1 on {len(to_clean)} file(s) ({minutes:.1f} min); replacing these MEPs' rows in the cleaned files ...")
            for kind in ("cleaned", "not_usable"):
                target = CLEANED / f"{platform}_comments_{kind}.csv"
                removed, added = replace_members_rows(target, staged / target.name, ids)
                say(f"          {target.name}: {removed:,} old rows out, {added:,} in")
        if "cap" in todo:
            minutes = run("cap", run_dir, ["bash", ROOT / "scripts" / "normalize_v2.sh", platform])
            say(f"cap       step 3 for {platform} ({minutes:.1f} min)")
        if "tag" in todo:
            before = sum(1 for _ in open(TAGS / f"{platform}.csv", encoding="utf-8")) if (TAGS / f"{platform}.csv").exists() else 0
            minutes = run("tag", run_dir, [PY, ROOT / "5_member_analysis" / "audit" / "tag_comments.py"],
                          env={"TAG_PLATFORMS": platform, "TAG_MEMBERS": ",".join(ids)})
            after = sum(1 for _ in open(TAGS / f"{platform}.csv", encoding="utf-8"))
            say(f"tag       step 2 for {platform}: {after - before:,} comments tagged ({minutes:.1f} min)")
        if "build" in todo:
            minutes = run("build", run_dir, [PY, ROOT / "scripts" / "run_notebook.py", PREPROCESS_NB],
                          env={"YT_PROJECT_DIR": str(ROOT), "STAGE": "build", "RUN_PLATFORMS": platform, "ONLY_MEMBERS": ",".join(ids)})
            say(f"build     step 4 for {platform}: {len(ids)} member file(s) ({minutes:.1f} min)")

    if "cluster" in todo:
        for name in ("clusters.csv", "member_analysis.csv"):   # rewritten whole by step 5: a copy, just in case
            if (CLUSTERING / name).exists():
                shutil.copy2(CLUSTERING / name, run_dir / f"before_{name}")
        cards = {m: CLUSTERING / "members" / f"{m}.json" for m in member_ids}
        before = {m: (p.stat().st_mtime if p.exists() else 0) for m, p in cards.items()}
        minutes = run("cluster", run_dir, [PY, CLUSTERING / "run_clustering.py", "--members", ",".join(member_ids)])
        log = (run_dir / "cluster.log").read_text(encoding="utf-8", errors="replace")
        skipped = "finished already (SKIP_DONE)" in log
        # members below step 5's minimum (MIN_ELIGIBLE_COMMENTS) get no card by design: listed, not a failure (10 Dec 2026: a
        # Commissioner with 27 comments stopped the run before the dashboard step)
        names = {u["mep"]["member_id"]: u["mep"]["full_name"] for u in units}
        too_few_line = next((line for line in log.splitlines()[::-1] if line.startswith("Skipped (fewer than")), "")
        too_few = {m for m in member_ids if names.get(m) and names[m] in too_few_line.split(": ", 1)[-1].split(", ")}
        stale = [m for m, p in cards.items() if m not in too_few and (not p.exists() or (p.stat().st_mtime <= before[m] and not skipped))]
        if stale:
            stop(f"step 5 didn't produce new results for {', '.join(stale)} (see {run_dir / 'cluster.log'})")
        if too_few:
            say(f"cluster   no card (fewer usable comments than step 5's minimum): {', '.join(names[m] for m in sorted(too_few))}")
        say(f"cluster   step 5 for {len(member_ids)} MEP(s) ({minutes:.1f} min); cards in {CLUSTERING.relative_to(ROOT)}/cards/")

    if "posts" in todo:
        for u in [u for u in units if u["platform"] in added_data.POST_FILES and u["mep"]["mep_id"] not in commissioners.ids()]:
            # (not a Commissioner's: their posts come through add_posts.py, and this would put their account in the MEP list)
            mep, platform = u["mep"], u["platform"]
            posts = added_data.posts_from_comments(platform, u["path"], mep, a.keep_unverified)   # the merged file: every post
            account = u["account"]
            url = posts[0]["source_url"] if posts else (account if platform != "instagram" else f"https://www.instagram.com/{account}/")
            added_data.save_added(mep["mep_id"], platform, url, posts, u["source"].name)
            say(f"posts     {len(posts):,} posts of {url} ({mep['full_name']})")
        for line in added_data.apply_accounts():
            say(f"          member list: {line}")
        for platform in sorted({u["platform"] for u in units} & set(added_data.POST_FILES)):
            out_n, in_n = added_data.apply_posts(platform)
            say(f"          {added_data.POST_FILES[platform].name}: {in_n:,} posts in" + (f", in place of {out_n:,} earlier rows" if out_n else ""))
        if any(u["mep"]["mep_id"] in commissioners.ids() for u in units):
            say("posts     the Commissioners' own posts arrive through scripts/add_posts.py, not with comments")
        if any(u["platform"] not in added_data.POST_FILES for u in units):
            say("posts     TikTok / LinkedIn / YouTube: their own posts arrive through scripts/add_posts.py, not with comments")

    if "dashboard" in todo:
        minutes = 0
        # the site, then MAIA's card files from it (member_cards.jsonl, platform_cards.jsonl): they read people.json
        for script in ("build_map.py", "export_for_chroma.py", "export_platform_cards.py"):
            minutes += run("dashboard", run_dir, ["python3", script], cwd=ROOT / "2_dashboard")
        say(f"dashboard rebuilt into {SITE.relative_to(ROOT)}/, MAIA's card files in 2_dashboard/output/chroma/ ({minutes:.1f} min)")

    note = unfinished_note(started)
    if note:
        say(note)
    mep_ids = ",".join(sorted({u["mep"]["mep_id"] for u in units} - commissioners.ids()))   # MAIA: MEPs only, until it takes the Commissioners
    say(f"\nDone in {(time.time() - started) / 60:.0f} min. Logs: {run_dir.relative_to(ROOT)}/")
    say("Put it live (the dashboard code is unchanged, so only the data goes up):")
    say(f'  cd "{ROOT}"')
    say("  " + DEPLOY.format(version=next_version()))
    if not mep_ids:
        say("MAIA: nothing to load (only Commissioners: MAIA leaves them out until it takes them)")
        return
    say("Then MAIA's database, for these MEPs (check first; the vector gate stops it on any gap):")
    say(f'  cd "{ROOT.parent / "maia" / "maia-ingest"}" && DATABASE_URL=... ../.venv/bin/python -m maia_ingest --delta --members {mep_ids} --embed openai --check')


if __name__ == "__main__":
    main()
