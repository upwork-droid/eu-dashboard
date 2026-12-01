"""The platforms whose own-post deliveries come in (the MEPs' post texts, translated): ONE list, read by every step.

  own_posts.py                      merges a delivery into <folder>/<platform>_posts_translated.csv (the column map below)
  make_post_files.py, make_comment_post_files.py   lay the merged posts over the dashboard's post file (lay_over, below)
  5_member_analysis/post_topics/post_topics.py     what they post about, per platform
  2_dashboard/build_map.py, template/tail.html     the platform's card on the dashboard (people.json key, name, note)
  2_dashboard/export_platform_cards.py             MAIA's platform cards
  maia/maia-ingest (sources.OWN_POSTS)             MAIA's platform_posts
A new platform = one entry here (and its delivery run through scripts/add_posts.py). Standard library only: the post-file
scripts and the dashboard build run with plain python3.
"""
import csv
import os
import sys

csv.field_size_limit(sys.maxsize)
HERE = os.path.dirname(os.path.abspath(__file__))

# platform -> folder (in 1_social_media), the dashboard's post file and its key in build_map.PLAT, the card's key in people.json,
# the name shown, a line for the card's "How this was made", the delivery's column for each merged column (missing = empty), and
# counts: False when the delivery's counts must not replace the post file's (default True: a delivery's counts are the newer)
PLATFORMS = {
    "x": {
        "name": "X", "folder": "X_posts_translated", "post_file": "all_X_profiles_posts.csv", "dash": "x", "card": "xa",
        "note": 'X gives no list of who reacted, so there is no "who engages" section as on LinkedIn.',
        "map": {"mep_id": "mep_id", "full_name": "mep_profile_name", "user_name": "user_name", "source_url": "source_url",
                "post_id": "post_id", "post_created_at_utc": "post_created_at_utc", "post_url": "post_url", "text_original": "text",
                "text_en": "translated_comment", "text_status": "post_text_status", "reactions_total": "reactions_total",
                "comments_total": "count_of_comments", "views_total": "count_of_views",
                "collected_at_utc": "post_text_collected_at_utc", "Fit in period": "Fit in period"}},
    "facebook": {
        "name": "Facebook", "folder": "FB_posts_translated", "post_file": "all_fb_profiles_posts.csv", "dash": "fb", "card": "fa",
        "note": 'The Facebook posts come with reaction counts but not who reacted, so there is no "who engages" section as on LinkedIn.',
        "map": {"mep_id": "mep_id", "full_name": "full_name", "source_url": "source_url", "post_id": "post_id",
                "post_created_at_utc": "post_created_at_utc", "post_url": "post_url", "text_original": "text",
                "text_en": "translated_comment", "reactions_total": "reactions_total", "comments_total": "comments_total",
                "shares_total": "shares_total", "collected_at_utc": "collected_at_utc", "Fit in period": "Fit in period"}},
    # Instagram, TikTok and YouTube: deliveries made by post_texts.py (the captions / the videos' texts, translated), in its columns
    "instagram": {
        "name": "Instagram", "folder": "IG_posts_translated", "post_file": "all_ig_profiles_posts.csv", "dash": "ig", "card": "ia",
        "counts": False,   # the captions come without counts (post_texts.py copies the post file's): the file's own counts stay
        "note": 'The Instagram posts come with like counts but not who liked them, so there is no "who engages" section as on LinkedIn.',
        "map": {c: c for c in ("mep_id", "full_name", "source_url", "post_id", "post_created_at_utc", "post_url", "reactions_total",
                               "comments_total", "collected_at_utc", "Fit in period")} | {"text_original": "text", "text_en": "translated_comment"}},
    "tiktok": {
        "name": "TikTok", "folder": "TT_posts_translated", "post_file": "all_tiktok_profiles_posts.csv", "dash": "tt", "card": "ta",
        "note": 'TikTok videos come without who liked them, so there is no "who engages" section as on LinkedIn.',
        "map": {c: c for c in ("mep_id", "full_name", "source_url", "post_id", "post_created_at_utc", "post_url", "reactions_total",
                               "comments_total", "collected_at_utc", "Fit in period")} | {"text_original": "text", "text_en": "translated_comment"}},
    "youtube": {
        "name": "YouTube", "folder": "YT_posts_translated", "post_file": "all_profiles_yt_videos.csv", "dash": "yt", "card": "ya",
        "note": 'The text of a video is its title and description. YouTube gives like counts but not who liked a video, so there is no "who engages" section as on LinkedIn.',
        "map": {c: c for c in ("mep_id", "full_name", "source_url", "post_id", "post_created_at_utc", "post_url", "reactions_total",
                               "comments_total", "views_total", "collected_at_utc", "Fit in period")} | {"text_original": "text", "text_en": "translated_comment"}},
}


def period(root=None):
    """The dashboard's period (2_dashboard/config.json period_start / period_end, ISO dates; end '' = open): every count, topic and
    MAIA row of the own posts follows it, so a card never counts posts the dashboard leaves out. -> (start, end) as 'YYYY-MM-DD'."""
    import json
    cfg = os.path.join(root or os.path.dirname(HERE), "2_dashboard", "config.json")
    c = json.load(open(cfg, encoding="utf-8"))
    return (c.get("period_start") or "2026-01-01"), (c.get("period_end") or "")


def in_period(created_at, start, end=""):
    """A post's date (ISO, any time part) within the period."""
    day = (created_at or "")[:10]
    return bool(day) and day >= start and (not end or day <= end)


def merged_path(platform):
    """The merged posts of every delivery (own_posts.py writes it)."""
    return os.path.join(HERE, PLATFORMS[platform]["folder"], f"{platform}_posts_translated.csv")


def topics_path(root, platform):
    """What they post about (post_topics.py writes it; build_map.py reads it)."""
    return os.path.join(root, "5_member_analysis", "post_topics", platform, f"{platform}_post_topics.json")


COUNTS = ("reactions_total", "comments_total", "shares_total")


def lay_over(platform):
    """The merged own posts laid over the dashboard's post file: a post the file lacks is added (in the file's columns), a known
    post takes the delivery's counts when it has them (a post in both keeps the file's other columns, e.g. its comment count from
    the comment data). Nothing is deleted. Returns (added, updated); (0, 0) without a merged file."""
    own, out = merged_path(platform), os.path.join(HERE, PLATFORMS[platform]["post_file"])
    if not os.path.exists(own) or not os.path.exists(out):
        return 0, 0
    with open(out, encoding="utf-8-sig", newline="") as f:
        rd = csv.DictReader(f)
        cols, rows = rd.fieldnames, list(rd)
    known = {r["post_id"]: r for r in rows if r.get("post_id")}
    added = updated = 0
    with open(own, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            pid = (r.get("post_id") or "").strip()
            if not pid or (r.get("Fit in period") or "Y").strip().upper() != "Y":
                continue
            p = known.get(pid)
            if p is None:
                p = known[pid] = {c: r.get(c, "") for c in cols}
                p["Fit in period"] = "Y"
                if "comments_collected" in cols:
                    p["comments_collected"] = "0"
                rows.append(p)
                added += 1
                continue
            if not PLATFORMS[platform].get("counts", True):
                continue
            before = [p.get(c) for c in COUNTS]
            for c in COUNTS:
                if c in cols and (r.get(c) or "").strip():
                    p[c] = r[c]
            if "collected_at_utc" in cols:
                p["collected_at_utc"] = max(p.get("collected_at_utc") or "", r.get("collected_at_utc") or "")
            updated += before != [p.get(c) for c in COUNTS]
    rows.sort(key=lambda p: (p.get("source_url") or "", p.get("post_created_at_utc") or ""))
    tmp = out + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, out)
    return added, updated


def lay_over_files(written):
    """lay_over for every platform whose post file a script just wrote (the scripts call this before added_data.apply_posts)."""
    for platform, e in PLATFORMS.items():
        if e["post_file"] in written:
            added, updated = lay_over(platform)
            if added or updated:
                print(f"{e['name']}: {added:,} posts added and {updated:,} counts updated from the post deliveries ({e['folder']})")
