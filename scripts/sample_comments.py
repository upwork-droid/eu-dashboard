#!/usr/bin/env python3
"""A random sample of comments per platform (comments under the MEPs' posts), for testing things separately.

  ~/miniconda3/envs/profile_analysis/bin/python -I scripts/sample_comments.py              (from EU_TPD_dashboard)
  ... --rows 500 --seed 7                                                             (another size / another draw)

Draws from step 1's usable top-level comments (1_social_media/cleaned_comments), evenly at random with a fixed seed, so
the same command gives the same rows. Writes one file per platform to 1_social_media/samples/:
  comments_sample_<rows>_<platform>.csv   (opens in Excel)
"""
import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent          # EU_TPD_dashboard
if ROOT.name != "EU_TPD_dashboard":
    sys.exit(f"not the EU_TPD_dashboard folder: {ROOT}")
DATA = ROOT / "1_social_media"
# platform: (original text, English, date, likes, post ID, post link, comment ID or None)
COLUMNS = {
    "facebook": ("text", "translated_comment", "post_created_at_utc", "reaction_count", "fixed_post_id", "source_url", None),
    "instagram": ("text", "translated_comment", "timestamp", "likes", "post_id", "post_url", "comment_id"),
    "x": ("text", "translated_comment", "comment_created_at_utc", "reactions_total", "post_id", "post_url", "comment_id"),
    "linkedin": ("text", "translated_comment", "comment_created_at_utc", "likes", "post_id", "post_url", "comment_id"),
    "tiktok": ("comment", "translated_text", "published_at", "like_count", "post_id", "post_url", "comment_id"),
    "youtube": ("comment", "translated_text", "comment_published_at", "like_count", "video_id", "source_file", "comment_id"),
}


def draw(platform, rows, seed):
    """An even random sample of the usable top-level comments, in one pass (the smallest random numbers win)."""
    orig, en, when, likes, post, link, comment = COLUMNS[platform]
    use = {"member_id", "is_top_level", "analysis_eligible", orig, en, when, likes, post, link} | ({comment} if comment else set())
    rng = np.random.default_rng(seed)
    best = None
    for chunk in pd.read_csv(DATA / "cleaned_comments" / f"{platform}_comments_cleaned.csv", dtype=str,
                             keep_default_na=False, encoding="utf-8-sig", usecols=lambda c: c in use, chunksize=500_000):
        chunk = chunk.assign(_r=rng.random(len(chunk)))
        chunk = chunk[(chunk["is_top_level"] == "True") & (chunk["analysis_eligible"] == "True")]
        best = chunk if best is None else pd.concat([best, chunk], ignore_index=True)
        best = best.nsmallest(rows, "_r")
    best = best.sort_values("_r").reset_index(drop=True)
    return pd.DataFrame({
        "platform": platform, "member_id": best["member_id"], "post_id": best[post], "post_url": best[link],
        "comment_id": best[comment] if comment else "", "date": best[when].str[:10], "likes": best[likes],
        "original_text": best[orig], "english_text": best[en],
    })


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rows", type=int, default=1000)
    ap.add_argument("--seed", type=int, default=20261118)
    a = ap.parse_args()
    meps = pd.read_csv(DATA / "All_MEPs" / "EU_Parliament_all_MEPs.csv", dtype=str, keep_default_na=False,
                       encoding="utf-8-sig", usecols=["mep_id", "full_name", "country", "political_group"]).set_index("mep_id")
    parts = []
    for i, platform in enumerate(COLUMNS):
        sample = draw(platform, a.rows, a.seed + i)
        mep_id = sample["member_id"].str.rsplit("-", n=1).str[-1]   # member_id = <slug>-<mep_id>
        sample.insert(1, "mep", mep_id.map(meps["full_name"]))
        sample.insert(2, "country", mep_id.map(meps["country"]))
        sample.insert(3, "political_group", mep_id.map(meps["political_group"]))
        parts.append(sample)
        print(f"{platform:10} {len(sample):,} comments from {sample['member_id'].nunique()} MEPs", flush=True)
    out = DATA / "samples"
    out.mkdir(exist_ok=True)
    for part in parts:
        path = out / f"comments_sample_{a.rows}_{part['platform'].iloc[0]}.csv"
        part.to_csv(path, index=False, encoding="utf-8-sig")
        print(f"written: {path}")


if __name__ == "__main__":
    main()
