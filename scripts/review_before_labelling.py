#!/usr/bin/env python3
"""Two Excel files to look at before the labelling pass (step 5 with the AI):

  ~/miniconda3/envs/profile_analysis/bin/python -I scripts/review_before_labelling.py      (from EU_TPD_dashboard)

5_member_analysis/clustering/review/themes_review.xlsx
    one row per theme (unlabelled): MEP, country, group, platform, size, share, cohesion (how alike its comments are; low = a
    loose catch-all theme) and the example comments the labelling AI will read; a per-MEP sheet with the themes per platform
5_member_analysis/audit/review/tags_review.xlsx
    500 random tagged comments per platform (from what the cap kept): the comment, its kind and its stance, one sheet per platform
"""
import glob
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE

ROOT = Path(__file__).resolve().parent.parent          # EU_TPD_dashboard
if ROOT.name != "EU_TPD_dashboard":
    sys.exit(f"not the EU_TPD_dashboard folder: {ROOT}")
CLUSTERING = ROOT / "5_member_analysis" / "clustering"
AUDIT = ROOT / "5_member_analysis" / "audit"
NORMALIZED = ROOT / "1_social_media" / "normalized_comments"
TEXT = {"facebook": ("text", "translated_comment"), "instagram": ("text", "translated_comment"),
        "x": ("text", "translated_comment"), "linkedin": ("text", "translated_comment"),
        "tiktok": ("comment", "translated_text"), "youtube": ("comment", "translated_text")}
KIND = {"S": "specific", "P": "generic support", "C": "generic criticism", "O": "other"}
STANCE = {"+": "for the MEP", "-": "against the MEP", "0": "neither / mixed"}
EXAMPLES = 6


def clean(v):
    return ILLEGAL_CHARACTERS_RE.sub("", str(v))[:1000]


def write(path, sheets, wide=()):
    path.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(path, engine="openpyxl") as w:
        for name, frame in sheets.items():
            frame = frame.copy()
            for c in frame.columns:
                if frame[c].dtype == object:
                    frame[c] = frame[c].map(clean)
            frame.to_excel(w, sheet_name=name, index=False)
        for ws in w.book.worksheets:
            ws.freeze_panes = "A2"
            for col in ws.columns:
                head = str(col[0].value or "")
                ws.column_dimensions[col[0].column_letter].width = 55 if head in wide or head.startswith("example") else min(max(len(head) + 2, 10), 30)
    print(f"written: {path}")


def themes():
    rows, per_mep = [], []
    for path in sorted(glob.glob(str(CLUSTERING / "members" / "*.json"))):
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        m = d["member"]
        base = {"MEP": m["member_name_en"], "country": m.get("priority"), "group": m.get("priority_group"), "party": m.get("party")}
        mep = {**base, "themes": 0}
        for platform, p in d["platforms"].items():
            mep[f"{platform} comments"] = p.get("usable_comments", 0)
            mep[f"{platform} themes"] = len(p.get("clusters") or [])
            mep["themes"] += len(p.get("clusters") or [])
            for c in p.get("clusters") or []:
                ex = (c.get("examples") or [])[:EXAMPLES]
                rows.append({**base, "platform": platform, "theme": c["cluster_id"], "comments": c["comments"],
                             "share of platform %": round(100 * (c.get("share") or 0), 1), "cohesion": c.get("cohesion"),
                             **{f"example {i + 1}": (ex[i] if i < len(ex) else "") for i in range(EXAMPLES)}})
        per_mep.append(mep)
    t = pd.DataFrame(rows)
    readme = pd.DataFrame([
        ("What this is", "Every theme of the clustering (step 5, before the AI names them): one row per theme, largest first per MEP "
                         "and platform. The examples are the first 6 of the 15 the labelling AI reads (the 10 closest to the theme's "
                         "centre, then 5 at random); it gives each theme a name, a one-line description and a stance toward the MEP."),
        ("comments / share", "Comments in the theme, and its share of that MEP's comments on that platform."),
        ("cohesion", "How alike the theme's comments are (0 to 1). Low (under about 0.3) = a loose mix of short or varied "
                     "comments; high = one clear subject."),
        ("Not clustered", "MEPs with fewer than 30 usable comments on all platforms together (18 of 701)."),
    ], columns=["column", "meaning"])
    write(CLUSTERING / "review" / "themes_review.xlsx",
          {"read me": readme, "themes": t, "per MEP": pd.DataFrame(per_mep).fillna(0)}, wide=("meaning",))
    return len(t), len(per_mep)


def sample(path, columns, rows, seed):
    rng, best = np.random.default_rng(seed), None
    for chunk in pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8-sig", usecols=lambda c: c in columns,
                             chunksize=500_000):
        chunk = chunk.assign(_r=rng.random(len(chunk)))
        best = chunk if best is None else pd.concat([best, chunk], ignore_index=True)
        best = best.nsmallest(rows, "_r")
    return best.sort_values("_r").drop(columns="_r").reset_index(drop=True)


def tags(rows=500):
    sheets, summary = {}, []
    for i, (platform, (orig, en)) in enumerate(TEXT.items()):
        tagged = pd.read_csv(AUDIT / "usefulness_tags" / f"{platform}.csv", dtype=str, keep_default_na=False,
                             usecols=["key", "kind", "stance"]).drop_duplicates("key").set_index("key")
        s = sample(NORMALIZED / f"{platform}_comments_normalized.csv", {"member_id", orig, en}, rows, 20261119 + i)
        s["key"] = [hashlib.sha256(f"{o}\x1f{e}".encode("utf-8")).hexdigest()[:24] for o, e in zip(s[orig], s[en])]
        out = pd.DataFrame({"member_id": s["member_id"], "English": s[en], "original": s[orig],
                            "kind": s["key"].map(tagged["kind"]).map(KIND).fillna("not tagged"),
                            "stance": s["key"].map(tagged["stance"]).map(STANCE).fillna("")})
        sheets[platform] = out
        kinds = tagged["kind"].value_counts(normalize=True)
        stances = tagged["stance"].value_counts(normalize=True)
        summary.append({"platform": platform, "tagged": len(tagged), "sample untagged": int((out["kind"] == "not tagged").sum()),
                        **{f"{v} %": round(100 * kinds.get(k, 0), 1) for k, v in KIND.items()},
                        **{f"{v} %": round(100 * stances.get(k, 0), 1) for k, v in STANCE.items()}})
        print(f"  tags: {platform} done", flush=True)
    write(AUDIT / "review" / "tags_review.xlsx", {"summary (all tags)": pd.DataFrame(summary), **sheets}, wide=("English", "original"))


if __name__ == "__main__":
    n_themes, n_meps = themes()
    print(f"  {n_themes:,} themes of {n_meps} MEPs")
    tags()
