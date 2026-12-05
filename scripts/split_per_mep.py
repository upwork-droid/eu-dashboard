"""Splits the combined TikTok, LinkedIn and YouTube comment files into one file per MEP, as Facebook, Instagram and X already are
(4 Dec 2026): then a delivery for any platform replaces or merges one MEP's file (scripts/add_data.py), and one flow serves all six.

  ~/miniconda3/envs/profile_analysis/bin/python scripts/split_per_mep.py --out /private/tmp/split_check       # a copy, for the check
  ~/miniconda3/envs/profile_analysis/bin/python scripts/split_per_mep.py --into-members                       # the real folders

Every row keeps every column and its text exactly (read as the notebook reads: text, no NA guessing, utf-8-sig), in its order within
its MEP. Each row's MEP: TikTok and LinkedIn by their mep_id, which must be in the member list; YouTube by its video in
all_profiles_yt_videos.csv (the notebook's own lookup). A row whose MEP isn't known stops the split with the list: nothing is dropped
or guessed. Files: <platform>/<mep_id>.csv (--out), or 1_social_media/<platform folder>/members/<mep_id>.csv (--into-members: only
after the check, scripts/check_split.py, shows the cleaned output identical; the combined files stay where they are).
"""
import argparse
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
SOCIAL = ROOT / "1_social_media"
READ = dict(dtype=str, keep_default_na=False, encoding="utf-8-sig")
MEMBERS = SOCIAL / "All_MEPs" / "EU_Parliament_all_MEPs.csv"
VIDEOS = SOCIAL / "all_profiles_yt_videos.csv"
COMBINED = {
    "tiktok": ("TT_translated_comments", lambda: [SOCIAL / "TT_translated_comments" / "TT_MEP_full_comments_cleaned_translated.csv"]),
    "linkedin": ("LI_translated_comments", lambda: [SOCIAL / "LI_translated_comments" / "linkedin_comments_translated.csv"]),
    "youtube": ("YT_translated_comments",
                lambda: sorted((SOCIAL / "YT_translated_comments").glob("youtube_comments_for_translation_part_*_translated*.csv"))),
}


def owners(platform, frame, known):
    """Each row's mep_id (a Series), and the rows whose MEP isn't known (a DataFrame)."""
    if platform == "youtube":
        videos = pd.read_csv(VIDEOS, usecols=["post_id", "mep_id"], **READ).drop_duplicates("post_id").set_index("post_id")["mep_id"]
        mep = frame["video_id"].map(videos).fillna("")
    else:
        mep = frame["mep_id"].astype(str).str.strip()
    bad = frame[~mep.isin(known)]
    return mep, bad


def split(platform, out_dir):
    folder, combined = COMBINED[platform]
    paths = combined()
    if not paths or any(not p.is_file() for p in paths):
        sys.exit(f"{platform}: combined input missing: {[str(p) for p in paths]}")
    known = set(pd.read_csv(MEMBERS, usecols=["mep_id"], **READ)["mep_id"].str.strip())
    frame = pd.concat([pd.read_csv(p, **READ) for p in paths], ignore_index=True)
    columns = list(frame.columns)
    mep, bad = owners(platform, frame, known)
    if len(bad):
        key = "video_id" if platform == "youtube" else "mep_id"
        sample = bad[key].value_counts().head(10).to_dict()
        sys.exit(f"{platform}: {len(bad):,} rows have no known MEP ({key}: {sample}); nothing was written. Fix the source "
                 f"(the member list, or the video list for YouTube), then split again.")
    out = out_dir / platform
    out.mkdir(parents=True, exist_ok=True)
    if any(out.glob("*.csv")):
        sys.exit(f"{out} already has files: split into an empty folder")
    sizes = {}
    for mep_id, rows in frame.groupby(mep, sort=True):
        rows[columns].to_csv(out / f"{mep_id}.csv", index=False, encoding="utf-8-sig")
        sizes[mep_id] = len(rows)
    print(f"{platform:9} {len(frame):>10,} rows from {len(paths)} file(s) -> {len(sizes):,} MEP files in {out}"
          f"  (largest {max(sizes.values()):,} rows, smallest {min(sizes.values()):,})")
    return len(frame), sizes


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    where = ap.add_mutually_exclusive_group(required=True)
    where.add_argument("--out", type=Path, help="a folder for a copy (the check): <out>/<platform>/<mep_id>.csv")
    where.add_argument("--into-members", action="store_true", help="each platform's members/ folder (after the check passes)")
    ap.add_argument("--platforms", default="tiktok,linkedin,youtube")
    a = ap.parse_args()
    for platform in [p for p in a.platforms.split(",") if p]:
        if platform not in COMBINED:
            sys.exit(f"--platforms: {platform} is not one of {', '.join(COMBINED)}")
        if a.into_members:   # split beside it first, then moved in: members/ is never half-filled
            target = SOCIAL / COMBINED[platform][0]
            out = target / "members"
            if out.is_dir() and any(out.glob("*.csv")):
                sys.exit(f"{out} already has files: the split was done before")
            tmp = target / "_split_tmp"
            split(platform, tmp)
            out.mkdir(exist_ok=True)
            for f in sorted((tmp / platform).glob("*.csv")):
                f.rename(out / f.name)
            (tmp / platform).rmdir()
            tmp.rmdir()
        else:
            split(platform, a.out)


if __name__ == "__main__":
    main()
