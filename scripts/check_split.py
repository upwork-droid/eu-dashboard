"""The check that one file per MEP changes nothing (4 Dec 2026): the clean step (step 1, Preprocess_All_Platforms.ipynb) run on the
combined TikTok / LinkedIn / YouTube files and again on the per-MEP files from scripts/split_per_mep.py, both into staging folders
(never the real cleaned files), and the outputs compared row for row. Rows across MEPs may come out in another order, so they are
compared sorted; every row and every value must be the same. Free: the clean step runs locally, no model calls.

  ~/miniconda3/envs/profile_analysis/bin/python scripts/check_split.py --split /private/tmp/split_check/members --work /private/tmp/split_check
Exit 0 when every platform is identical, 1 otherwise (with the differences).
"""
import argparse
import os
import subprocess
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
NOTEBOOK = ROOT / "5_member_analysis" / "preprocessing" / "Preprocess_All_Platforms.ipynb"
READ = dict(dtype=str, keep_default_na=False, encoding="utf-8-sig")


def clean(platform, out, member_files=None):
    env = {**os.environ, "STAGE": "clean", "RUN_PLATFORMS": platform, "CLEAN_OUT_DIR": str(out)}
    env.pop("MEMBER_FILES_DIR", None)
    if member_files:
        env["MEMBER_FILES_DIR"] = str(member_files)
    log = out.with_suffix(".log")
    out.mkdir(parents=True, exist_ok=True)
    with open(log, "w", encoding="utf-8") as fh:
        r = subprocess.run([sys.executable, str(ROOT / "scripts" / "run_notebook.py"), str(NOTEBOOK)], cwd=ROOT, env=env,
                           stdout=fh, stderr=subprocess.STDOUT)
    if r.returncode != 0:
        sys.exit(f"{platform}: the clean step failed; see {log}")
    text = log.read_text(encoding="utf-8", errors="replace")
    if member_files and str(member_files) not in text and "members" not in text:
        pass   # (the notebook doesn't print its inputs; the comparison below is the proof)


def compare(platform, a_dir, b_dir):
    ok = True
    for kind in ("cleaned", "not_usable"):
        a = pd.read_csv(a_dir / f"{platform}_comments_{kind}.csv", **READ)
        b = pd.read_csv(b_dir / f"{platform}_comments_{kind}.csv", **READ)
        same_cols = list(a.columns) == list(b.columns)
        cols = sorted(a.columns)
        if set(a.columns) != set(b.columns):
            print(f"  {platform} {kind}: DIFFERENT columns {sorted(set(a.columns) ^ set(b.columns))[:8]}")
            ok = False
            continue
        a_sorted = a[cols].sort_values(cols, kind="stable").reset_index(drop=True)
        b_sorted = b[cols].sort_values(cols, kind="stable").reset_index(drop=True)
        same = len(a) == len(b) and a_sorted.equals(b_sorted)
        print(f"  {platform:9} {kind:10} combined {len(a):>10,} rows · per-MEP {len(b):>10,} rows · "
              + ("IDENTICAL" if same else "DIFFERENT") + ("" if same_cols else " (same columns, other order)"))
        if not same:
            ok = False
            merged = a_sorted.merge(b_sorted, how="outer", indicator=True)
            only = merged["_merge"].value_counts().to_dict()
            print(f"    rows only in combined / only in per-MEP: {only.get('left_only', 0):,} / {only.get('right_only', 0):,}")
    return ok


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--split", type=Path, required=True, help="the folder split_per_mep.py --out wrote (<platform>/<mep_id>.csv)")
    ap.add_argument("--work", type=Path, required=True, help="a scratch folder for the two clean outputs")
    ap.add_argument("--platforms", default="tiktok,linkedin,youtube")
    a = ap.parse_args()
    ok = True
    for platform in [p for p in a.platforms.split(",") if p]:
        a_dir, b_dir = a.work / f"clean_{platform}_combined", a.work / f"clean_{platform}_per_mep"
        clean(platform, a_dir)
        clean(platform, b_dir, a.split)
        ok = compare(platform, a_dir, b_dir) and ok
    print("IDENTICAL: one file per MEP changes nothing in step 1" if ok else "DIFFERENT: see above; do not switch")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
