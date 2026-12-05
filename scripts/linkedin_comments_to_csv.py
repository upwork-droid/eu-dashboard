#!/usr/bin/env python3
"""LinkedIn comments as one CSV, shaped like the other platforms' translated comment files, for step 1.

  ~/miniconda3/envs/profile_analysis/bin/python -I scripts/linkedin_comments_to_csv.py      (from EU_TPD_dashboard)

Reads 1_social_media/LI_translated_comments/profiles/<handle>_posts_data_processed.json (one per MEP profile, translated
with ICA): the raw part (source_data) gives each comment's date, likes and author; the processed part (posts) gives its
English translation, matched by comment ID. Writes, in 1_social_media/LI_translated_comments/:
  linkedin_comments_translated.csv   one row per comment (top-level and replies; is_reply marks replies)
  linkedin_posts_translated.csv      one row per post: the MEP's own post text, original and English
The MEP comes from 1_social_media/all_linkedin_profiles_posts.csv (account_key "in/<handle>" -> mep_id), which also gives the
post dates. A comment is the MEP's own when its author's handle is the profile's handle.

New profiles (5 Dec 2026): LinkedIn is one file per MEP now (scripts/split_per_mep.py), so a new or updated profile is a delivery:
  ... linkedin_comments_to_csv.py --profiles profiles/<handle>_posts_data_processed.json --out-dir ~/Downloads/li_delivery
  ... scripts/add_data.py ~/Downloads/li_delivery/linkedin_comments_translated.csv        (merged into each MEP's file)
A profile whose MEP isn't in the post list stops the conversion before anything is written (it was left out with a note at the
end); --skip-unmatched leaves such profiles out on purpose, and lists them.
"""
import argparse
import csv
import json
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent          # EU_TPD_dashboard
if ROOT.name != "EU_TPD_dashboard":
    sys.exit(f"not the EU_TPD_dashboard folder: {ROOT}")
DATA = ROOT / "1_social_media"
LI = DATA / "LI_translated_comments"
SUFFIX = "_posts_data_processed.json"
COMMENT_FIELDS = ["mep_id", "account_key", "profile_url", "post_id", "post_url", "post_created_at_utc", "comment_id",
                  "parent_comment_id", "is_reply", "comment_created_at_utc", "text", "translated_comment",
                  "translation_status", "likes", "reported_replies_count", "author_username", "is_author_reply",
                  "source_file"]
POST_FIELDS = ["mep_id", "account_key", "post_id", "post_url", "post_created_at_utc", "text_original", "text_en",
               "translation_status", "comments"]


def norm(text):
    return unicodedata.normalize("NFC", str(text or "")).casefold()


def id_time(value):
    """LinkedIn IDs hold their creation time: milliseconds since 1970 in the bits above 22 (used when no date is given)."""
    text = str(value or "")
    if not text.isdigit():
        return ""
    return datetime.fromtimestamp((int(text) >> 22) / 1000, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")


def as_list(value):
    if isinstance(value, list):
        return value
    if isinstance(value, str) and value.strip().startswith("["):
        try:
            parsed = json.loads(value)
            return parsed if isinstance(parsed, list) else []
        except ValueError:
            return []
    return []


def source_comments(data):
    """comment_id -> the raw comment (date, likes, author), replies included."""
    found = {}

    def walk(comments):
        for comment in comments or []:
            if isinstance(comment, dict) and comment.get("comment_id"):
                found[str(comment["comment_id"])] = comment
                walk(as_list(comment.get("replies")))
    for post in (data.get("source_data") or {}).get("posts", []) or []:
        walk(post.get("comments"))
    return found


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--profiles", nargs="+", type=Path, help="only these profile JSON files (a delivery); default: every profile")
    ap.add_argument("--out-dir", type=Path, help="with --profiles: where the delivery's two CSVs go (default: LI_translated_comments)")
    ap.add_argument("--skip-unmatched", action="store_true", help="leave out profiles with no MEP, on purpose (they are listed)")
    a = ap.parse_args()
    out_dir = a.out_dir.expanduser() if a.out_dir else LI
    out_dir.mkdir(parents=True, exist_ok=True)
    with open(DATA / "all_linkedin_profiles_posts.csv", encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    key_to_mep, post_dates = {}, {}
    for row in rows:
        key_to_mep[norm(row["account_key"])] = row["mep_id"]
        if row.get("post_created_at_utc"):
            post_dates[row["post_id"]] = row["post_created_at_utc"]

    files = sorted(p.expanduser().resolve() for p in a.profiles) if a.profiles else sorted((LI / "profiles").glob(f"*{SUFFIX}"))
    bad = [str(p) for p in files if not p.is_file() or not p.name.endswith(SUFFIX)]
    if bad:   # (a path with a stray space or a wrong name read as an unknown profile, 5 Dec 2026)
        sys.exit(f"not a profile file (<handle>{SUFFIX}): {bad}. Nothing was written.")

    def account_of(path):
        handle_name = path.name[: -len(SUFFIX)]
        return f"company/{handle_name[len('company_'):]}" if handle_name.startswith("company_") else f"in/{handle_name}"
    # every profile's MEP first: an unknown one stops it before anything is written (no silent drop, 5 Dec 2026)
    unmatched = [p.name[: -len(SUFFIX)] for p in files if not key_to_mep.get(norm(account_of(p)))]
    if unmatched and not a.skip_unmatched:
        sys.exit(f"no MEP in all_linkedin_profiles_posts.csv for: {unmatched}. Add them to the post list, or leave them out on purpose "
                 "with --skip-unmatched. Nothing was written.")
    unmatched, counts = [], {"profiles": 0, "comments": 0, "replies": 0, "translated": 0, "own": 0, "posts": 0}
    with open(out_dir / "linkedin_comments_translated.csv", "w", encoding="utf-8-sig", newline="") as c_out, \
            open(out_dir / "linkedin_posts_translated.csv", "w", encoding="utf-8-sig", newline="") as p_out:
        comments_w = csv.DictWriter(c_out, fieldnames=COMMENT_FIELDS)
        posts_w = csv.DictWriter(p_out, fieldnames=POST_FIELDS)
        comments_w.writeheader()
        posts_w.writeheader()
        for path in files:
            handle_name = path.name[: -len(SUFFIX)]
            company = handle_name.startswith("company_")
            account_key = f"company/{handle_name[len('company_'):]}" if company else f"in/{handle_name}"
            mep_id = key_to_mep.get(norm(account_key))
            if not mep_id:
                unmatched.append(path.name)
                continue
            profile_url = f"https://www.linkedin.com/{account_key}/"
            data = json.loads(path.read_text(encoding="utf-8"))
            raw = source_comments(data)
            counts["profiles"] += 1
            for post in data.get("posts", []) or []:
                post_id = str(post.get("post_id") or "")
                posted = post_dates.get(post_id) or id_time(post_id)
                comments = post.get("comments", []) or []
                posts_w.writerow({"mep_id": mep_id, "account_key": account_key, "post_id": post_id,
                                  "post_url": post.get("post_url", ""), "post_created_at_utc": posted,
                                  "text_original": post.get("text_original", ""), "text_en": post.get("text_en", ""),
                                  "translation_status": post.get("translation_status", ""), "comments": len(comments)})
                counts["posts"] += 1
                record_to_comment = {c.get("record_id"): str(c.get("comment_id") or "") for c in comments}
                for comment in comments:
                    comment_id = str(comment.get("comment_id") or "")
                    source = raw.get(comment_id, {})
                    parent = comment.get("parent_record_id")
                    is_reply = parent not in (None, "", "None")
                    translated = comment.get("translation_status") == "completed"
                    author = str(source.get("username") or "")
                    own = bool(author) and norm(author) == norm(handle_name.removeprefix("company_"))
                    comments_w.writerow({
                        "mep_id": mep_id, "account_key": account_key, "profile_url": profile_url,
                        "post_id": post_id, "post_url": post.get("post_url", ""), "post_created_at_utc": posted,
                        "comment_id": comment_id,
                        "parent_comment_id": record_to_comment.get(parent, "") if is_reply else "",
                        "is_reply": "true" if is_reply else "false",
                        "comment_created_at_utc": source.get("timestamp") or id_time(comment_id),
                        "text": comment.get("text_original", ""),
                        "translated_comment": comment.get("text_en", "") if translated else "",
                        "translation_status": comment.get("translation_status", ""),
                        "likes": source.get("likes", ""), "reported_replies_count": source.get("reported_replies_count", ""),
                        "author_username": author, "is_author_reply": "true" if own else "false",
                        "source_file": path.name,
                    })
                    counts["comments"] += 1
                    counts["replies"] += is_reply
                    counts["translated"] += translated
                    counts["own"] += own
    print(f"LinkedIn: {counts['profiles']} profiles, {counts['posts']:,} posts, {counts['comments']:,} comments "
          f"({counts['replies']:,} replies, {counts['translated']:,} translated, {counts['own']:,} by the MEP)")
    print(f"written: {out_dir / 'linkedin_comments_translated.csv'}\n         {out_dir / 'linkedin_posts_translated.csv'}")
    if unmatched:   # only with --skip-unmatched (e.g. emma-wiesner, pr-laurent-castillo: not in the MEP list)
        print(f"LEFT OUT ON PURPOSE (--skip-unmatched), no MEP for: {[name[: -len(SUFFIX)] for name in unmatched]}")


if __name__ == "__main__":
    main()
