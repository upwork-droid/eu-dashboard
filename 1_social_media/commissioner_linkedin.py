"""The Commissioners' LinkedIn delivery (processed JSONs, one per account) -> what the MEPs' LinkedIn data goes through (10 Dec 2026).

  cd "/Users/urtepuodziunaite/Desktop/November 2026/EU_TPD_dashboard"
  ~/miniconda3/envs/profile_analysis/bin/python 1_social_media/commissioner_linkedin.py deliveries/commissioners/linkedin_2026-12-10 --check
  ~/miniconda3/envs/profile_analysis/bin/python 1_social_media/commissioner_linkedin.py deliveries/commissioners/linkedin_2026-12-10

Three steps, each the MEPs' own:
  posts     their posts into all_linkedin_profiles_posts.csv (one row per post, under their mep_id 9900xx, as their posts on the other
            platforms since 9 Dec): build_map.py takes Commissioner rows out of the MEPs' numbers (COMM_KEYS) and shows them only in a
            build with commissioner_posts on. Merged by post_id: a delivered post replaces its row, every other row is kept; the file
            it replaces goes to 1_social_media/_replaced/<time>/ first.
  audience  make_linkedin_audience.py on the delivery: who engages, post topics (the card's "LinkedIn: who engages"); it adds the
            Commissioners' accounts to linkedin_audience_summary.json, the MEPs' entries stay as they are.
  comments  scripts/linkedin_comments_to_csv.py on the delivery -> <delivery>/comments/linkedin_comments_translated.csv, a comment
            delivery for scripts/add_data.py (the comment cards).
Each account is found by its link in 2_dashboard/data/commissioners.csv (linkedin_url or linkedin_url_2): an account the list doesn't
give stops the run before anything is written.
"""
import argparse
import ast
import csv
import json
import shutil
import subprocess
import sys
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if ROOT.name != "EU_TPD_dashboard":
    sys.exit(f"not the EU_TPD_dashboard folder: {ROOT}")
sys.path.insert(0, str(HERE))
import commissioners  # noqa: E402

POSTS = HERE / "all_linkedin_profiles_posts.csv"
SUFFIX = "_posts_data_processed.json"
csv.field_size_limit(sys.maxsize)


def info(post):
    v = post.get("post_info") or {}
    return v if isinstance(v, dict) else ast.literal_eval(v)


def num(v):
    try:
        return str(int(float(v)))
    except (TypeError, ValueError):
        return ""


def rows_of(path, owner, url):
    stem = unicodedata.normalize("NFC", path.name[: -len(SUFFIX)])
    data = json.loads(path.read_text(encoding="utf-8"))
    out = []
    for p in (data.get("source_data") or {}).get("posts") or []:
        pid = str(p.get("post_id") or "").strip()
        if not pid.isdigit():
            continue
        i = info(p)
        when = datetime.fromtimestamp((int(pid) >> 22) / 1000, timezone.utc).isoformat()   # LinkedIn activity ids carry the post time
        out.append({"account_key": f"in/{stem}", "mep_id": owner["mep_id"], "full_name": owner["name"], "country": owner["member_state"],
                    "political_group": "European Commission", "source_url": url, "post_id": f"urn:li:activity:{pid}",
                    "post_created_at_utc": when, "post_url": p.get("resolved_url") or p.get("source_url") or "",
                    "post_type": i.get("post_type") or "", "reactions_total": num(i.get("reactions_count")),
                    "comments_total": num(i.get("comments_count")), "shares_total": num(i.get("shares_count")),
                    "Fit in period": "Y", "source_file": f"{stem}.csv"})
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("folder", type=Path, help="the delivery: a folder of <handle>_posts_data_processed.json")
    ap.add_argument("--check", action="store_true", help="show what it would do; write nothing")
    a = ap.parse_args()
    folder = a.folder.expanduser().resolve()
    files = sorted(p for p in folder.glob(f"*{SUFFIX}") if not p.name.startswith("."))
    if not files:
        sys.exit(f"no *{SUFFIX} in {folder}")

    # every account's Commissioner first: an unknown one stops it before anything is written
    known = commissioners.accounts("linkedin")
    found, lost = [], []
    for f in files:
        stem = unicodedata.normalize("NFC", f.name[: -len(SUFFIX)])
        key = commissioners.handle(f"https://www.linkedin.com/in/{stem}")
        owner = known.get(key)
        if not owner:
            lost.append(stem)
            continue
        url = next(owner[c] for c in ("linkedin_url", "linkedin_url_2") if commissioners.handle(owner.get(c)) == key)
        found.append((f, owner, url))
    if lost:
        sys.exit(f"{len(lost)} account(s) not in {commissioners.LIST} (add each to its Commissioner's linkedin_url or linkedin_url_2): "
                 f"{lost}. Nothing was written.")

    new = []
    for f, owner, url in found:
        r = rows_of(f, owner, url)
        new += r
        print(f"  {owner['name']:<24} {f.name[: -len(SUFFIX)]:<34} {len(r):>4} posts")
    with open(POSTS, encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        cols, old = reader.fieldnames, list(reader)
    ids = {r["post_id"] for r in new}
    kept = [r for r in old if r["post_id"] not in ids]
    mep_rows = sum(1 for r in old if not r.get("mep_id", "").startswith("9900"))
    print(f"posts: {len(new)} Commissioner posts from {len(found)} accounts; {len(old) - len(kept)} rows of the post file replaced, "
          f"{len(kept)} kept ({mep_rows} MEP rows, unchanged)")
    if a.check:
        print("--check: nothing written")
        return

    backup = HERE / "_replaced" / time.strftime("%Y%m%d-%H%M%S")
    backup.mkdir(parents=True, exist_ok=True)
    shutil.copy2(POSTS, backup / POSTS.name)
    tmp = POSTS.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(kept)
        w.writerows({c: r.get(c, "") for c in cols} for r in new)
    tmp.replace(POSTS)
    print(f"posts: written ({POSTS.name}; the previous file in {backup.relative_to(ROOT)})")

    print("audience: make_linkedin_audience.py ...", flush=True)
    subprocess.run([sys.executable, str(HERE / "make_linkedin_audience.py"), str(folder)], check=True)

    out = folder / "comments"
    print(f"comments: linkedin_comments_to_csv.py -> {out.relative_to(ROOT)} ...", flush=True)
    subprocess.run([sys.executable, str(ROOT / "scripts" / "linkedin_comments_to_csv.py"), "--profiles", *map(str, (f for f, _, _ in found)),
                    "--out-dir", str(out)], check=True)
    print(f"\nNext (the comment cards): scripts/add_data.py {(out / 'linkedin_comments_translated.csv').relative_to(ROOT)} --check")


if __name__ == "__main__":
    main()
