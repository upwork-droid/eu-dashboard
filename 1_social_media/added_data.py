"""Accounts and posts added later (scripts/add_data.py), kept apart so a rebuild of the post files keeps them.

  added/accounts.csv                       mep_id, platform, url, file, added_at: an MEP's account the member list didn't have
  added/posts/<platform>/<account>.csv     that account's posts, in the columns of the platform's post file

apply_accounts() puts each added account into the member list (All_MEPs/EU_Parliament_all_MEPs_enriched.csv): in
<platform>_url when it is empty, else in <platform>_url_2 (the dashboard adds the two accounts' posts together).
apply_posts(platform) puts the added posts into the dashboard's post file in place of any earlier rows of the same account.
make_post_files.py and make_comment_post_files.py call apply_posts at the end, so a rebuild from the exports keeps them.
Every post counts ("Fit in period" Y): the dashboard's period runs to the latest post date in the data.

Re-apply everything (e.g. after the member list or a post file was replaced):  python3 1_social_media/added_data.py
Standard library only: the post-file scripts run with plain python3.
"""
import csv
import datetime
import os
import re
import sys
from pathlib import Path

csv.field_size_limit(sys.maxsize)
HERE = Path(__file__).resolve().parent
ADDED = HERE / "added"
ACCOUNTS = ADDED / "accounts.csv"
ACCOUNT_FIELDS = ["mep_id", "platform", "url", "file", "added_at"]
MEP_LIST = HERE / "All_MEPs" / "EU_Parliament_all_MEPs_enriched.csv"
POST_FILES = {"facebook": HERE / "all_fb_profiles_posts.csv", "instagram": HERE / "all_ig_profiles_posts.csv",
              "x": HERE / "all_X_profiles_posts.csv"}


def account_key(url):
    """One key per account, whatever form the link or username was written in."""
    v = str(url or "").strip().lower().rstrip("/")
    if "profile.php" in v:
        return re.sub(r"^(https?://)?(www\.|m\.|web\.)?", "", v)
    v = re.sub(r"^(https?://)?(www\.|m\.|web\.|mobile\.)?", "", v.split("?")[0]).rstrip("/")
    m = re.match(r"(?:[a-z]{2}\.)?linkedin\.com/(?:in|company)/([^/]+)", v)   # a page inside a LinkedIn profile -> the profile
    if m:
        return m.group(1)
    return v.rsplit("/", 1)[-1]


def read_rows(path):
    """(header, rows, how it was written: BOM, line ending), so a rewrite keeps the file's form."""
    raw = path.read_bytes()
    bom = raw.startswith(b"\xef\xbb\xbf")
    newline = "\r\n" if b"\r\n" in raw[:65536] else "\n"
    with open(path, encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        return reader.fieldnames, list(reader), (bom, newline)


def write_rows(path, header, rows, form):
    bom, newline = form
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8-sig" if bom else "utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, header, extrasaction="ignore", lineterminator=newline)
        writer.writeheader()
        writer.writerows(rows)
    os.replace(tmp, path)


# ---------------------------------------------------------------------------------------------------------------------------
def posts_from_comments(platform, path, mep, keep_unverified=False):
    """One row per post, from a comment file of one account, in the columns of the platform's post file."""
    header = read_rows(POST_FILES[platform])[0]
    posts = {}
    with open(path, encoding="utf-8-sig", newline="") as fh:
        for r in csv.DictReader(fh):
            if not keep_unverified and r.get("Validated") == "unverified_no_post_evidence":   # as prepare leaves them out
                continue
            if platform == "facebook":
                pid = (r.get("fixed_post_id") or r.get("post_id") or "").strip()
                if not pid:
                    continue
                p = posts.get(pid)
                if not p:
                    url = r.get("group_source_url") or r.get("source_url") or ""
                    p = posts[pid] = {
                        "account_key": account_key(url), "mep_id": mep["mep_id"], "full_name": mep["full_name"],
                        "country": mep.get("country", ""), "political_group": mep.get("political_group", ""), "source_url": url,
                        "post_id": pid, "post_created_at_utc": r.get("post_created_at_utc", ""), "post_url": r.get("post_url", ""),
                        "collected_at_utc": r.get("collected_at_utc", ""), "Fit in period": "Y", "comments_count": 0,
                        "source_file": Path(path).name,
                        **{c: r.get(c, "") for c in header if c.startswith(("reactions_", "comments_total", "shares_total", "reaction_"))}}
                for c in ("reactions_total", "comments_total", "shares_total"):   # post-level numbers: take them where given
                    if not p.get(c) and r.get(c):
                        p[c] = r[c]
                if r.get("record_type", "comment") == "comment":
                    p["comments_count"] += 1
            elif platform == "instagram":
                pid = (r.get("post_url") or "").rstrip("/").rsplit("/", 1)[-1] or (r.get("post_id") or "").strip()
                if not pid:
                    continue
                when = r.get("export_updated_at") or r.get("timestamp") or ""
                p = posts.get(pid)
                if not p:
                    user = (r.get("post_username") or "").strip()
                    p = posts[pid] = {
                        "account_key": user.lower(), "mep_id": mep["mep_id"], "full_name": mep["full_name"],
                        "country": mep.get("country", ""), "political_group": mep.get("political_group", ""),
                        "source_url": f"https://www.instagram.com/{user}/", "post_id": pid,
                        "post_created_at_utc": r.get("post_timestamp", ""), "post_url": r.get("post_url", ""),
                        "post_type": r.get("type", ""), "reactions_total": "", "comments_total": "", "shares_total": "",
                        "Fit in period": "Y", "source_file": Path(path).name, "_when": ""}
                likes = (r.get("post_likes") or "").strip()
                if likes.isdigit() and when >= p["_when"]:   # the latest like / comment count seen for the post
                    p["reactions_total"], p["comments_total"], p["_when"] = likes, (r.get("post_comments_count") or "").strip(), when
            else:   # x: as make_comment_post_files.py (one row per post that received comments; the date is in the post ID)
                pid = (r.get("post_id") or "").strip()
                if not pid.isdigit():
                    continue
                p = posts.get(pid)
                if not p:
                    stamp = ((int(pid) >> 22) + 1288834974657) / 1000
                    p = posts[pid] = {
                        "mep_id": mep["mep_id"], "full_name": mep["full_name"], "source_url": r.get("source_url", ""),
                        "post_id": pid, "post_created_at_utc": datetime.datetime.fromtimestamp(stamp, datetime.timezone.utc)
                        .strftime("%Y-%m-%dT%H:%M:%SZ"), "post_url": r.get("post_url", ""), "reactions_total": "",
                        "comments_total": "", "comments_collected": 0, "collected_at_utc": "", "Fit in period": "Y"}
                p["comments_collected"] += 1
                p["collected_at_utc"] = max(p["collected_at_utc"], (r.get("collected_at_utc") or "")[:10])
    return [{k: v for k, v in p.items() if not k.startswith("_")} for p in posts.values()]


def add_account(mep_id, platform, url, file):
    """Records an account only (its posts come from elsewhere, e.g. X posts from the comment files)."""
    ADDED.mkdir(exist_ok=True)
    key = account_key(url)
    rows = read_rows(ACCOUNTS)[1] if ACCOUNTS.exists() else []
    if any(r["platform"] == platform and account_key(r["url"]) == key for r in rows):
        return
    rows.append({"mep_id": mep_id, "platform": platform, "url": url, "file": file,
                 "added_at": datetime.datetime.now().isoformat(timespec="seconds")})
    write_rows(ACCOUNTS, ACCOUNT_FIELDS, rows, (False, "\n"))


def save_added(mep_id, platform, url, posts, file):
    """Records the account and keeps its posts in added/ (replacing what an earlier run kept for the same account)."""
    ADDED.mkdir(exist_ok=True)
    key = account_key(url)
    rows = read_rows(ACCOUNTS)[1] if ACCOUNTS.exists() else []
    rows = [r for r in rows if not (r["platform"] == platform and account_key(r["url"]) == key)]
    rows.append({"mep_id": mep_id, "platform": platform, "url": url, "file": file,
                 "added_at": datetime.datetime.now().isoformat(timespec="seconds")})
    write_rows(ACCOUNTS, ACCOUNT_FIELDS, rows, (False, "\n"))
    folder = ADDED / "posts" / platform
    folder.mkdir(parents=True, exist_ok=True)
    header = read_rows(POST_FILES[platform])[0]
    write_rows(folder / f"{re.sub(r'[^a-z0-9._-]+', '_', key)}.csv", header, posts, (False, "\n"))


def apply_accounts():
    """Each added account into the member list: <platform>_url if empty, else <platform>_url_2. Returns what changed."""
    if not ACCOUNTS.exists():
        return []
    header, meps, form = read_rows(MEP_LIST)
    by_id = {m["mep_id"]: m for m in meps}
    changes = []
    for a in read_rows(ACCOUNTS)[1]:
        m = by_id.get(a["mep_id"])
        if m is None:
            changes.append(f"mep_id {a['mep_id']} not in the member list: {a['url']} not added")
            continue
        columns = [f"{a['platform']}_url", f"{a['platform']}_url_2"]
        if any(account_key(m.get(c)) == account_key(a["url"]) for c in columns if m.get(c)):
            continue   # already there
        free = next((c for c in columns if c in header and not m.get(c)), None)
        if free is None:
            changes.append(f"{m['full_name']}: {a['platform']} url and url 2 are both taken; {a['url']} not added")
            continue
        m[free] = a["url"]
        changes.append(f"{m['full_name']}: {a['url']} added as {free}")
    if any(" added as " in c for c in changes):
        write_rows(MEP_LIST, header, meps, form)
    return changes


def apply_posts(platform):
    """The added posts into the platform's post file, in place of earlier rows of the same accounts. Returns (out, in)."""
    folder = ADDED / "posts" / platform
    files = sorted(folder.glob("*.csv")) if folder.is_dir() else []
    if not files or not POST_FILES[platform].exists():
        return 0, 0
    header, rows, form = read_rows(POST_FILES[platform])
    added = [r for f in files for r in read_rows(f)[1]]
    keys = {account_key(r["source_url"]) for r in added}
    kept = [r for r in rows if account_key(r.get("source_url")) not in keys]
    write_rows(POST_FILES[platform], header, kept + added, form)
    return len(rows) - len(kept), len(added)


if __name__ == "__main__":
    for line in apply_accounts():
        print(line)
    for platform in POST_FILES:
        out, added = apply_posts(platform)
        if added:
            print(f"{POST_FILES[platform].name}: {out:,} earlier rows of the added accounts replaced by {added:,} added posts")
