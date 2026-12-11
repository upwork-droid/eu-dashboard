"""The Commissioners' comment deliveries -> comment deliveries in the MEPs' formats, for scripts/add_data.py (10 Dec 2026).

  cd "/Users/urtepuodziunaite/Desktop/November 2026/EU_TPD_dashboard"
  ~/miniconda3/envs/profile_analysis/bin/python 1_social_media/commissioner_comments.py --check
  ~/miniconda3/envs/profile_analysis/bin/python 1_social_media/commissioner_comments.py
  ~/miniconda3/envs/profile_analysis/bin/python scripts/add_data.py deliveries/commissioners/comments_<date>/*/*.csv --check

Reads (deliveries/commissioners/, the collector's files as delivered):
  Facebook   Commisioners_FB_comments.zip              one file per account, already in the MEPs' Facebook format: copied as it is
  Instagram  Commisioners_IG_comments_translated.zip   one file per account (translated_post_text = the comment in English). The
             account is the posts' author (post_author_username, the same as the file name): the collector's profile_username
             names the profile whose scrape found the post and is wrong for 11 of the 21 files (10 Dec 2026: Ursula von der
             Leyen's 52,894 comments were labelled andriuskubilius.lt). A file with two authors, or an author other than its
             name, stops the run.
  TikTok     Commisioners_TT_comments_translated.zip   one file per account (translated_comment_text)
  YouTube    Commissioners_YT_comments.zip             one file per channel; 10 comments, not translated: the original text is used
LinkedIn comes through 1_social_media/commissioner_linkedin.py (its comments step writes the LinkedIn delivery).
Writes deliveries/commissioners/comments_<date>/<platform>/: Facebook and Instagram one file per account (add_data finds the
Commissioner from the file), TikTok and YouTube one combined file (each row's mep_id; YouTube: its video's, from the video list).
Each account is found by its link in 2_dashboard/data/commissioners.csv: an account the list doesn't give stops the run before
anything is written.
"""
import argparse
import csv
import io
import shutil
import sys
import time
import unicodedata
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if ROOT.name != "EU_TPD_dashboard":
    sys.exit(f"not the EU_TPD_dashboard folder: {ROOT}")
sys.path.insert(0, str(HERE))
import commissioners  # noqa: E402

csv.field_size_limit(sys.maxsize)
SRC = ROOT / "deliveries" / "commissioners"
ZIPS = {"facebook": "Commisioners_FB_comments.zip", "instagram": "Commisioners_IG_comments_translated.zip",
        "tiktok": "Commisioners_TT_comments_translated.zip", "youtube": "Commissioners_YT_comments.zip"}
# the MEPs' input columns (scripts/add_data.PLATFORMS), filled from the Commissioners' files
IG = ["text", "translated_comment", "post_id", "post_url", "mep_id", "comment_id", "parent_comment_id", "is_reply", "author", "username",
      "author_id", "profile_url", "timestamp", "likes", "export_updated_at", "post_timestamp", "post_username"]
TT = ["comment", "translated_text", "post_id", "post_url", "video_author_username", "video_author_profile_url", "mep_id", "comment_id",
      "parent_comment_id", "reply_to_comment_id", "published_at", "like_count", "reported_reply_count", "author_id", "username",
      "display_name", "last_collected_at"]
YT = ["comment", "translated_text", "source_file", "source_author", "is_reply", "source_profile_url", "comment_id", "video_id",
      "parent_comment_id", "comment_published_at", "comment_updated_at", "like_count", "video_published_at", "author_channel_id",
      "author", "scraped_at"]


def files(platform):
    z = zipfile.ZipFile(SRC / ZIPS[platform])
    for name in sorted(z.namelist()):
        if name.endswith(".csv") and not name.startswith("__MACOSX") and "/._" not in name:
            yield unicodedata.normalize("NFC", Path(name).name), z.read(name).decode("utf-8-sig")


def table(text):
    return list(csv.DictReader(io.StringIO(text)))


def owner(platform, link, lost, where):
    r = commissioners.accounts(platform).get(commissioners.handle(link))
    if not r:
        lost.append(f"{platform}: {link} ({where})")
    return r


def convert(lost):
    """-> {platform: [(file name, columns, rows)]} and the per-Commissioner counts; unknown accounts go into `lost`."""
    out, counts = {}, {}

    def count(platform, r, n):
        counts.setdefault(r["name"] if r else "?", {}).setdefault(platform, 0)
        counts[r["name"] if r else "?"][platform] += n

    # Facebook: already the MEPs' format (Full name (English) names the Commissioner: add_data matches it to the list)
    fb = []
    for name, text in files("facebook"):
        rows = table(text)
        names = {x.get("Full name (English)", "") for x in rows} - {""}
        r = commissioners.by_name().get(commissioners.fold(next(iter(names)))) if len(names) == 1 else None
        if not r:
            lost.append(f"facebook: {name} (name {sorted(names)[:3]} not in the list)")
        comments = sum(1 for x in rows if x.get("record_type", "comment") == "comment")
        count("facebook", r, comments)
        if comments:   # an empty account file (no comments collected) is left out: nothing to add
            fb.append((name, list(rows[0].keys()), rows))
    out["facebook"] = fb

    ig = []
    for name, text in files("instagram"):
        rows = table(text)
        authors = {x["post_author_username"] for x in rows}
        account = name.removesuffix("_IG_comments.csv")
        if rows and authors != {account}:
            lost.append(f"instagram: {name} has posts by {sorted(authors)[:5]}, not (only) by {account}")
            continue
        r = owner("instagram", f"https://www.instagram.com/{account}/", lost, name) if rows else None
        conv = [{"text": x["comment"], "translated_comment": x["translated_post_text"], "post_id": x["post_id"], "post_url": x["post_url"],
                 "mep_id": r["mep_id"] if r else "", "comment_id": x["comment_id"], "parent_comment_id": x["parent_comment_id"],
                 "is_reply": "true" if x["parent_comment_id"] else "false", "author": x["comment_author"],
                 "username": x["comment_author_username"], "author_id": x["comment_author_id"], "profile_url": x["comment_author_url"],
                 "timestamp": x["comment_timestamp"], "likes": x["comment_likes"], "export_updated_at": x["export_updated_at"],
                 "post_timestamp": x["published_at"], "post_username": x["post_author_username"]} for x in rows]
        count("instagram", r, len(conv))
        if conv:
            ig.append((f"{account}_comments.csv", IG, conv))
    out["instagram"] = ig

    tt = []
    for name, text in files("tiktok"):
        for x in table(text):
            r = owner("tiktok", f"https://www.tiktok.com/@{x['tiktok_user']}", lost, name)
            tt.append({"comment": x["comment_text"], "translated_text": x["translated_comment_text"], "post_id": x["video_id"],
                       "post_url": x["video_url"], "video_author_username": x["tiktok_user"],
                       "video_author_profile_url": f"https://www.tiktok.com/@{x['tiktok_user']}", "mep_id": r["mep_id"] if r else "",
                       "comment_id": x["comment_id"], "parent_comment_id": x["parent_comment_id"],
                       "reply_to_comment_id": x["reply_to_reply_id"] or "0", "published_at": x["create_time_iso"],
                       "like_count": x["loved_count"], "reported_reply_count": x["replies_count"], "author_id": x["unique_user_id"],
                       "username": x["unique_user_id"], "display_name": x["user_nickname"], "last_collected_at": ""})
            count("tiktok", r, 1)
    out["tiktok"] = [("commissioners_tiktok_comments.csv", TT, tt)] if tt else []

    videos = {}
    with open(HERE / "all_profiles_yt_videos.csv", encoding="utf-8-sig", newline="") as fh:
        for v in csv.DictReader(fh):
            videos.setdefault(v["post_id"], v["mep_id"])
    ids = {r["mep_id"]: r for r in commissioners.rows()}
    yt = []
    for name, text in files("youtube"):
        for x in table(text):
            r = ids.get(videos.get(x["video_id"], ""))
            if not r:
                lost.append(f"youtube: video {x['video_id']} ({name}) is not a Commissioner's in all_profiles_yt_videos.csv")
            yt.append({"comment": x["text_original"], "translated_text": x["text_original"], "source_file": x["video_url"],
                       "source_author": x["commissioner_name"], "is_reply": "Y" if x["is_reply"].lower() == "true" else "N",
                       "source_profile_url": f"https://www.youtube.com/channel/{x['video_channel_id']}", "comment_id": x["comment_id"],
                       "video_id": x["video_id"], "parent_comment_id": x["parent_id"], "comment_published_at": x["published_at_utc"],
                       "comment_updated_at": x["updated_at_utc"], "like_count": x["like_count"],
                       "video_published_at": x["video_published_at_utc"], "author_channel_id": x["author_channel_id"],
                       "author": x["author_display_name"], "scraped_at": x["collected_at_utc"]})
            count("youtube", r, 1)
    out["youtube"] = [("commissioners_youtube_comments.csv", YT, yt)] if yt else []
    return out, counts


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true", help="show what it would write; write nothing")
    a = ap.parse_args()
    lost = []
    out, counts = convert(lost)
    if lost:
        sys.exit(f"{len(lost)} account(s) or video(s) not found in {commissioners.LIST} / the video list:\n  " + "\n  ".join(lost)
                 + "\nNothing was written.")
    plats = ["facebook", "instagram", "tiktok", "youtube"]
    print(f"{'Commissioner':<26}" + "".join(f"{p:>11}" for p in plats))
    for name in sorted(counts):
        print(f"{name:<26}" + "".join(f"{counts[name].get(p, 0):>11,}" for p in plats))
    print(f"{'all':<26}" + "".join(f"{sum(c.get(p, 0) for c in counts.values()):>11,}" for p in plats))
    if a.check:
        print("--check: nothing written")
        return
    dest = SRC / f"comments_{time.strftime('%Y-%m-%d')}"
    if dest.exists():
        shutil.move(str(dest), str(dest.with_name(dest.name + time.strftime("_replaced_%H%M%S"))))
    for platform, items in out.items():
        (dest / platform).mkdir(parents=True, exist_ok=True)
        for name, cols, rows in items:
            with open(dest / platform / name, "w", encoding="utf-8-sig", newline="") as fh:
                w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
                w.writeheader()
                w.writerows(rows)
    written = sorted(str(p.relative_to(ROOT)) for p in dest.rglob("*.csv"))
    print(f"written: {len(written)} files in {dest.relative_to(ROOT)}/")
    print(f"Next: scripts/add_data.py {dest.relative_to(ROOT)}/*/*.csv --check")


if __name__ == "__main__":
    main()
