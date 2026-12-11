"""The MEPs' own posts (their text, translated), one merged file per platform, kept up to date delivery by delivery.

  python3 own_posts.py x ../deliveries/X_members_post_texts_translated.zip            # merge a delivery (zip or folder)
  python3 own_posts.py facebook ../deliveries/FB_EU_members_posts_texts_translated.zip
  python3 own_posts.py x <zip> --replace                                            # the delivery is complete: it replaces all
  python3 own_posts.py x <zip> --check                                              # what would change; nothing written
(scripts/add_posts.py runs this and everything after it: post counts, topics, dashboard.)

Writes  <platform folder>/<platform>_posts_translated.csv    one row per post (post_id), the merged posts of every delivery
        <platform folder>/deliveries.jsonl                     one line per delivery: when, which file, what it changed

Merge by post_id: a new post is added; a known post takes the delivery's counts (reactions, comments, views) and text, except that
a delivery without the text (post_text_status 'missing') never wipes a text collected before. Posts are never deleted, unless
--replace says the delivery is the complete set. The posts keep every row, also those with no text (they count as posts on the
dashboard); text_en is empty when the post has no words to translate (only links, mentions or emoji).
A new platform = one entry in own_post_platforms.PLATFORMS (the one list every step reads): where its merged file lives and how
its delivery's columns map.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import io
import json
import re
import sys
import unicodedata
import zipfile
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from own_post_platforms import PLATFORMS, merged_path as _merged_path  # noqa: E402  (the one list of own-post platforms)

READ = dict(dtype=str, keep_default_na=False, encoding="utf-8-sig")
COLUMNS = ["mep_id", "full_name", "user_name", "source_url", "post_id", "post_created_at_utc", "post_url", "text_original", "text_en",
           "text_status", "reactions_total", "comments_total", "shares_total", "views_total", "collected_at_utc", "Fit in period", "delivery"]
COUNTS = ["reactions_total", "comments_total", "shares_total", "views_total"]
WORDLESS = re.compile(r"https?://\S+|@\w+|#\w+|[^\w]", re.U)   # what is left of a post without links, mentions, tags and symbols


def merged_path(platform):
    return Path(_merged_path(platform))


def load(platform):
    """The merged posts (empty when there are none yet)."""
    path = merged_path(platform)
    return pd.read_csv(path, **READ).reindex(columns=COLUMNS, fill_value="") if path.exists() else pd.DataFrame(columns=COLUMNS)


def has_words(text):
    return bool(re.sub(r"\d", "", WORDLESS.sub("", text or "")).strip())


def read_delivery(platform, path):
    """Every CSV of a zip or a folder (macOS extras skipped), in the merged file's columns."""
    path = Path(path).expanduser().resolve()
    frames = []
    if path.suffix == ".zip":
        with zipfile.ZipFile(path) as z:
            for name in sorted(z.namelist()):
                if name.lower().endswith(".csv") and "__MACOSX" not in name and not Path(name).name.startswith("."):
                    frames.append(pd.read_csv(io.BytesIO(z.read(name)), **READ))
    elif path.is_dir():
        frames = [pd.read_csv(p, **READ) for p in sorted(path.rglob("*.csv")) if not p.name.startswith(".")]
    else:
        raise SystemExit(f"no such zip or folder: {path}")
    if not frames:
        raise SystemExit(f"no CSV files in {path}")
    raw = pd.concat(frames, ignore_index=True)
    cols = PLATFORMS[platform]["map"]
    missing = [src for src in ("mep_id", "post_id", "text", "translated_comment") if src in cols.values() and src not in raw.columns]
    if missing:
        raise SystemExit(f"the delivery has no column(s) {missing}: is it the {platform} post export?")
    out = pd.DataFrame({dst: raw[cols[dst]] if cols.get(dst) in raw.columns else "" for dst in COLUMNS if dst != "delivery"})
    out["text_original"] = out["text_original"].map(lambda t: unicodedata.normalize("NFC", t))
    out["text_en"] = [en if en.strip() else "" for en in out["text_en"]]
    out.loc[[not has_words(o) and not has_words(e) for o, e in zip(out["text_original"], out["text_en"])], "text_en"] = ""
    out["delivery"] = path.name
    return out.drop_duplicates("post_id", keep="last"), sha256(path)


def sha256(path):
    h = hashlib.sha256()
    files = [path] if path.is_file() else sorted(p for p in path.rglob("*.csv"))
    for f in files:
        with open(f, "rb") as fh:
            for piece in iter(lambda: fh.read(1 << 20), b""):
                h.update(piece)
    return h.hexdigest()[:16]


def merge(old, new, replace=False):
    """-> (merged, report). report per MEP: added, updated (text or counts), unchanged; text_changed = MEPs whose post texts changed."""
    if replace:
        old = old.iloc[0:0]
    old = old.set_index("post_id", drop=False)
    new = new.set_index("post_id", drop=False)
    known = new.index.intersection(old.index)
    fresh = new.index.difference(old.index)
    upd = new.loc[known].copy()
    lost = (upd["text_status"] == "missing") | (upd["text_original"].str.strip() == "")
    for col in ("text_original", "text_en", "text_status"):   # a delivery that lost the text keeps the one collected before
        upd.loc[lost, col] = old.loc[upd.index[lost], col]
    text_changed = set(new.loc[fresh, "mep_id"])
    diff = (upd["text_en"] != old.loc[known, "text_en"]) | (upd["text_original"] != old.loc[known, "text_original"])
    text_changed |= set(upd.loc[diff, "mep_id"])
    counts_changed = (upd[COUNTS] != old.loc[known, COUNTS]).any(axis=1)
    # a post that moves to another member (a collaboration post delivered under its other account) changes both members' posts:
    # both get their topics and counts redone (11 Dec 2026: before, a move counted as no change)
    moved = upd["mep_id"] != old.loc[known, "mep_id"]
    owners = set(upd.loc[moved, "mep_id"]) | set(old.loc[upd.index[moved], "mep_id"])
    text_changed |= owners
    merged = pd.concat([old.drop(index=known), upd, new.loc[fresh]])[COLUMNS].reset_index(drop=True)
    merged = merged.sort_values(["mep_id", "post_created_at_utc", "post_id"])
    report = {"posts_before": len(old), "posts_after": len(merged), "added": len(fresh), "text_changed": int(diff.sum()),
              "counts_changed": int(counts_changed.sum()), "moved": int(moved.sum()), "meps_with_new_text": sorted(text_changed, key=int),
              "meps_changed": sorted(text_changed | set(upd.loc[counts_changed, "mep_id"]), key=int)}
    return merged.reset_index(drop=True), report


def check_meps(frame, known_ids):
    """MEP numbers in the delivery that the member list doesn't have."""
    return sorted(set(frame["mep_id"]) - set(known_ids), key=lambda x: int(x) if x.isdigit() else 0)


def write(platform, merged, report, source, digest):
    folder = merged_path(platform).parent
    folder.mkdir(parents=True, exist_ok=True)
    tmp = merged_path(platform).with_suffix(".tmp")
    merged.to_csv(tmp, index=False, encoding="utf-8")
    tmp.replace(merged_path(platform))   # all at once: a reader never sees half a file
    with open(folder / "deliveries.jsonl", "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"at": datetime.datetime.now().isoformat(timespec="seconds"), "source": str(source), "sha256": digest,
                             **{k: v for k, v in report.items() if not k.startswith("meps_")},
                             "meps_changed": len(report["meps_changed"])}, ensure_ascii=False) + "\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("platform", choices=sorted(PLATFORMS))
    ap.add_argument("delivery")
    ap.add_argument("--replace", action="store_true", help="the delivery is the complete set: it replaces every post")
    ap.add_argument("--check", action="store_true", help="say what would change; write nothing")
    a = ap.parse_args()
    new, digest = read_delivery(a.platform, a.delivery)
    merged, report = merge(load(a.platform), new, a.replace)
    print(json.dumps({k: (v if not k.startswith("meps_") else len(v)) for k, v in report.items()}))
    if not a.check:
        write(a.platform, merged, report, a.delivery, digest)
        print(f"-> {merged_path(a.platform)}")


if __name__ == "__main__":
    main()
