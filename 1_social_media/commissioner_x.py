"""The Commissioners' X posts and comments (29 Dec 2026) -> the MEPs' two X formats, translated, for the steps every delivery takes.

  PY=~/miniconda3/envs/profile_analysis/bin/python
  $PY 1_social_media/commissioner_x.py --check       # accounts, counts, what is left to translate; no AI calls, nothing written
  $PY 1_social_media/commissioner_x.py --limit 40    # translate a few (kept), write nothing else
  $PY 1_social_media/commissioner_x.py               # translate the rest and write both deliveries

Reads deliveries/commissioners/Commissioners_X_posts_comments.zip: one posts file and one comments file, all accounts together, in
the original language. Each account is found by its link in 2_dashboard/data/commissioners.csv; one the list doesn't give, or a
comment under a post that isn't in the delivery or is another account's, stops the run: nothing is guessed or dropped.
Translation: post_texts.translate (ICA, free; its prompt, retries and keys). Every translation is kept by the text's hash in
translations.jsonl of the platform's folder first: a stop loses nothing, a rerun sends only what is left.
Writes (only once every text with words is translated)
  X_posts_translated/deliveries/commissioners_x_<date>/x_posts.csv        -> scripts/add_posts.py x <folder>
  deliveries/commissioners/comments_x_<date>/x/<account>__COM.csv         -> scripts/add_data.py <folder>/x/*.csv
"""
import argparse
import asyncio
import io
import sys
import time
import zipfile
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if ROOT.name != "EU_TPD_dashboard":
    sys.exit(f"not the EU_TPD_dashboard folder: {ROOT}")
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "scripts"))
import commissioners  # noqa: E402
import post_texts as T  # noqa: E402
from own_post_platforms import PLATFORMS  # noqa: E402

SOURCE = ROOT / "deliveries" / "commissioners" / "Commissioners_X_posts_comments.zip"
CACHES = {"posts": HERE / "X_posts_translated" / "translations.jsonl", "comments": HERE / "X_translated_comments" / "translations.jsonl"}


def read():
    """(posts, comments), each row with its Commissioner's mep_id and name from the list."""
    with zipfile.ZipFile(SOURCE) as z:
        names = [n for n in z.namelist() if n.endswith(".csv") and not n.startswith("__MACOSX")]
        frames = [pd.read_csv(io.BytesIO(z.read(n)), **T.READ) for n in names]
    posts = next(f for f in frames if "post_text" in f)
    comments = next(f for f in frames if "comment_text" in f)
    known = commissioners.accounts("x")
    lost = sorted({u for f in (posts, comments) for u in set(f["source_url"]) if commissioners.handle(u) not in known})
    if lost:
        sys.exit(f"account(s) not in {commissioners.LIST} (add each as its Commissioner's x_url): {lost}")
    for f in (posts, comments):
        owner = f["source_url"].map(lambda u: known[commissioners.handle(u)])
        f["mep_id"], f["name"] = owner.map(lambda r: r["mep_id"]), owner.map(lambda r: r["name"])
    of_post = posts.set_index("post_id")["mep_id"]
    if posts["post_id"].duplicated().any() or comments["comment_id"].duplicated().any():
        sys.exit("the delivery has the same post or comment twice")
    if (comments["post_id"].map(of_post) != comments["mep_id"]).any():
        sys.exit("comments under a post that is not in the delivery, or is another account's")
    return posts, comments


def english(texts, cache):
    """Each text's translation: '' for a text without words (as the MEPs' deliveries), None while it is not translated."""
    return [(cache.get(T.text_hash(t[:T.MAX_CHARS])) if T.has_words(t) else "") for t in texts]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true", help="no AI calls, nothing written")
    ap.add_argument("--limit", type=int, help="translate only this many of each, write no delivery (a test)")
    a = ap.parse_args()
    posts, comments = read()
    n = comments.groupby("name").size()
    for name, c in posts.groupby("name").size().items():
        print(f"{name:<26}{c:>7,} posts{n.get(name, 0):>9,} comments")
    print(f"{'all':<26}{len(posts):>7,} posts{len(comments):>9,} comments")
    left = 0
    for kind, texts in (("posts", posts["post_text"]), ("comments", comments["comment_text"])):
        cache = T.load_cache(CACHES[kind])
        todo = list({T.text_hash(t[:T.MAX_CHARS]): t for t, en in zip(texts, english(texts, cache)) if en is None}.items())
        print(f"{kind}: {len(todo):,} different texts to translate ({sum(len(t) for _, t in todo) / 1e6:.1f}M characters)", flush=True)
        if todo and not a.check:
            if asyncio.run(T.translate(todo[:a.limit] if a.limit else todo, CACHES[kind])) is None:
                sys.exit(1)
        left += sum(en is None for en in english(texts, T.load_cache(CACHES[kind])))
    if a.check or a.limit:
        return print("nothing written")
    if left:
        sys.exit(f"{left:,} texts are not translated yet: run again (only those are sent). No delivery written.")

    day = time.strftime("%Y%m%d")
    source = {"mep_id": posts["mep_id"], "mep_profile_name": posts["name"], "user_name": posts["user_name"],
              "source_url": posts["source_url"], "post_id": posts["post_id"], "post_created_at_utc": posts["post_created_at_utc"],
              "post_url": posts["post_url"], "text": posts["post_text"],
              "translated_comment": english(posts["post_text"], T.load_cache(CACHES["posts"])),
              "post_text_status": posts["post_text_status"], "reactions_total": posts["likes_total"],
              "count_of_comments": posts["comments_total"], "count_of_views": posts["views_total"],
              "post_text_collected_at_utc": posts["collected_at_utc"], "Fit in period": "Y"}
    assert set(PLATFORMS["x"]["map"].values()) <= set(source), "the X post format changed (own_post_platforms.py)"
    dest = HERE / "X_posts_translated" / "deliveries" / f"commissioners_x_{day}"
    dest.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(source).to_csv(dest / "x_posts.csv", index=False, encoding="utf-8")
    print(f"-> {dest.relative_to(ROOT)}")

    from add_data import PLATFORMS as STEP1
    comments = comments.rename(columns={"comment_text": "text"})
    comments["translated_comment"] = english(comments["text"], T.load_cache(CACHES["comments"]))
    dest = ROOT / "deliveries" / "commissioners" / f"comments_x_{day}" / "x"
    dest.mkdir(parents=True, exist_ok=True)
    for url, rows in comments.groupby("source_url"):
        rows[STEP1["x"]["columns"]].to_csv(dest / f"{commissioners.handle(url).rsplit('/', 1)[-1]}__COM.csv", index=False, encoding="utf-8-sig")
    print(f"-> {dest.relative_to(ROOT)}: {comments['source_url'].nunique()} files")


if __name__ == "__main__":
    main()
