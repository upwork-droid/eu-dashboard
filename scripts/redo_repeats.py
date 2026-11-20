#!/usr/bin/env python3
"""Re-applies step 1's repeat rule (5_member_analysis/preprocessing/comment_repeats.py) to the cleaned files in place, instead
of rerunning the whole clean stage (1.5 h). The rule is the last step of cleaning and reads only what the files already hold:
the MEP, the cleaned English text, the likes and the reply flag. Same result as a full rerun with the current rule; safe to
run again (the earlier repeat labels are undone first).

  ~/miniconda3/envs/profile_analysis/bin/python scripts/redo_repeats.py                 (all six platforms)
  ~/miniconda3/envs/profile_analysis/bin/python scripts/redo_repeats.py facebook x      (some)

Reads and rewrites 1_social_media/cleaned_comments/<platform>_comments_cleaned.csv and _not_usable.csv (via temporary files,
replaced only when both are complete). The big files are streamed in chunks, so memory stays low.
"""
import argparse
import os
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent          # EU_TPD_dashboard
if ROOT.name != "EU_TPD_dashboard":
    sys.exit(f"not the EU_TPD_dashboard folder: {ROOT}")
sys.path.insert(0, str(ROOT / "5_member_analysis" / "preprocessing"))
from comment_repeats import REPEAT_COLUMNS, mark_repeats  # noqa: E402

COLUMNS = {   # platform: (English text, likes) as step 1 writes them
    "facebook": ("translated_comment", "reaction_count"),
    "instagram": ("translated_comment", "likes"),
    "x": ("translated_comment", "reactions_total"),
    "linkedin": ("translated_comment", "likes"),
    "tiktok": ("translated_text", "like_count"),
    "youtube": ("translated_text", "like_count"),
}
CHUNK = 300_000
READ = dict(dtype=str, keep_default_na=False, encoding="utf-8-sig")


def redo(platform, folder):
    english, likes = COLUMNS[platform]
    files = [folder / f"{platform}_comments_cleaned.csv", folder / f"{platform}_comments_not_usable.csv"]
    headers = [pd.read_csv(path, nrows=0, **READ).columns.tolist() for path in files]
    if set(headers[0]) != set(headers[1]):
        sys.exit(f"{platform}: the cleaned and not-usable files have different columns")
    header = headers[0] + [c for c in REPEAT_COLUMNS if c not in headers[0]]

    # 1. Decide, from the rule's columns only: every row that is usable, or was set aside as a repeat, takes part again.
    need = ["member_id", english, likes, "is_top_level", "analysis_eligible", "validation_reason"]
    rows = pd.concat([pd.read_csv(path, usecols=need, **READ).assign(_file=i) for i, path in enumerate(files)],
                     ignore_index=True)
    rows["_pos"] = rows.groupby("_file").cumcount()
    before = {"usable": int((rows["_file"] == 0).sum()), "repeats": int(rows["validation_reason"].eq("repeated_text").sum())}
    taking_part = rows["analysis_eligible"].eq("True") | rows["validation_reason"].eq("repeated_text")
    repeated, copies, likes_total = mark_repeats(rows["member_id"], rows[english], rows[likes],
                                                 rows["is_top_level"].eq("True"), taking_part)
    decision = pd.DataFrame({"part": taking_part, "repeated": repeated, "copies": copies, "likes_total": likes_total,
                             "_file": rows["_file"], "_pos": rows["_pos"]})
    kept_likes_before = pd.to_numeric(rows.loc[rows["_file"] == 0, likes], errors="coerce").fillna(0).sum()
    usable_now = taking_part & ~repeated
    kept_likes_after = pd.to_numeric(rows.loc[usable_now, likes], errors="coerce").fillna(0).sum()
    top_before = int(((rows["_file"] == 0) & rows["is_top_level"].eq("True")).sum())
    top_after = int((usable_now & rows["is_top_level"].eq("True")).sum())
    del rows

    # 2. Stream both files through, relabel, and write each row to its new file.
    tmp = [path.with_name(path.name + ".tmp") for path in files]
    moved = [0, 0]
    with open(tmp[0], "w", encoding="utf-8-sig", newline="") as usable_out, \
            open(tmp[1], "w", encoding="utf-8-sig", newline="") as unusable_out:
        first = [True, True]
        for i, path in enumerate(files):
            d = decision[decision["_file"] == i].set_index("_pos")
            for chunk in pd.read_csv(path, chunksize=CHUNK, **READ):
                rule = d.loc[chunk.index]
                part, rep = rule["part"].to_numpy(), rule["repeated"].to_numpy()
                for column in REPEAT_COLUMNS:
                    if column not in chunk.columns:
                        chunk[column] = ""
                chunk.loc[part, "translation_action"] = "translate"
                chunk.loc[part, "validation_reason"] = "contains_text"
                chunk.loc[part, "analysis_eligible"] = "True"
                chunk.loc[part & rep, "translation_action"] = "skip"
                chunk.loc[part & rep, "validation_reason"] = "repeated_text"
                chunk.loc[part & rep, "analysis_eligible"] = "False"
                chunk["repeat_copies"] = rule["copies"].to_numpy()
                chunk["repeat_likes_total"] = rule["likes_total"].to_numpy()
                usable = chunk["analysis_eligible"].eq("True").to_numpy()
                moved[i] += int((usable != (i == 0)).sum())
                for target, mask in ((0, usable), (1, ~usable)):
                    out = usable_out if target == 0 else unusable_out
                    chunk.loc[mask, header].to_csv(out, header=first[target], index=False)
                    first[target] = False
    for t, path in zip(tmp, files):
        os.replace(t, path)
    print(f"{platform:10} usable {before['usable']:>10,} -> {int(usable_now.sum()):>10,} | top-level usable {top_before:>10,} -> "
          f"{top_after:>10,} | repeats set aside {before['repeats']:>9,} -> {int(repeated.sum()):>9,} | rows swapped "
          f"{moved[0] + moved[1]:>7,} | likes on usable comments {kept_likes_before:>12,.0f} -> {kept_likes_after:>12,.0f}",
          flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("platforms", nargs="*", default=list(COLUMNS), choices=list(COLUMNS))
    ap.add_argument("--folder", default=str(ROOT / "1_social_media" / "cleaned_comments"), help=argparse.SUPPRESS)
    args = ap.parse_args()
    for platform in args.platforms:
        redo(platform, Path(args.folder))
    print("done: the distribution chart is python3 -I scripts/generate_comment_distribution_graphs.py; then step 3")


if __name__ == "__main__":
    main()
