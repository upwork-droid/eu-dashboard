"""What a comment delivery is, for every platform, in one place (5 Dec 2026): where each MEP's (or account's) file lives, how a row
finds its MEP, and how a delivery is merged into the stored file. Used by scripts/add_data.py (and later refresh.py --new), so the
platforms are described once, not per script.

Every platform keeps one file per MEP or account (Facebook, Instagram, X per account; TikTok, LinkedIn, YouTube per MEP since the
split of 4 Dec 2026, scripts/split_per_mep.py). A delivery never overwrites what it doesn't hold:
  - by comment: a row's key is its post and its comment id (post as well: LinkedIn shows the same comment, same id, under a post and
    its reshare: 729 such pairs on 4 Dec 2026). A delivered row replaces the stored row with its key, a new key is added, a stored row
    the delivery doesn't have is kept.
  - Facebook, by post: its comments have no id (their key is their position under the post, which a new comment shifts), but a
    scrape collects a post's comments whole, so a delivered post replaces that post's comments and every other post is kept.
Nothing is dropped or guessed: a row whose MEP isn't known, a video with no owner, or one key with two different rows in a
delivery stops the delivery (DeliveryError) with the list. Rows repeated exactly in a delivery are counted and kept once.
"""
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
SOCIAL = ROOT / "1_social_media"
READ = dict(dtype=str, keep_default_na=False, encoding="utf-8-sig")
MEMBER_LIST = SOCIAL / "All_MEPs" / "EU_Parliament_all_MEPs.csv"
VIDEOS = SOCIAL / "all_profiles_yt_videos.csv"

PLATFORMS = {
    # unit: "account" (one file per account, found by scripts/add_data.find_mep) or "mep" (one file per MEP: <mep_id>.csv)
    # post / comment: the merge key's columns (comment None: merged by post); owner: how a row of a combined delivery finds its MEP
    "facebook": {"folder": SOCIAL / "FB_translated_comments" / "members_posts_translated", "pattern": "*.csv", "unit": "account",
                 "post": "fixed_post_id", "comment": None, "owner": None},
    "instagram": {"folder": SOCIAL / "IG_translated_comments" / "members_posts_translated_MEP", "pattern": "*_comments.csv",
                  "unit": "account", "post": "post_id", "comment": "comment_id", "owner": None},
    "x": {"folder": SOCIAL / "X_translated_comments" / "X_members_comments_translated", "pattern": "*.csv", "unit": "account",
          "post": "post_id", "comment": "comment_id", "owner": None},
    "tiktok": {"folder": SOCIAL / "TT_translated_comments" / "members", "pattern": "*.csv", "unit": "mep",
               "post": "post_id", "comment": "comment_id", "owner": "mep_id"},
    "linkedin": {"folder": SOCIAL / "LI_translated_comments" / "members", "pattern": "*.csv", "unit": "mep",
                 "post": "post_id", "comment": "comment_id", "owner": "mep_id"},
    "youtube": {"folder": SOCIAL / "YT_translated_comments" / "members", "pattern": "*.csv", "unit": "mep",
                "post": "video_id", "comment": "comment_id", "owner": "video"},
}


class DeliveryError(Exception):
    """The delivery can't go in as it is: the message lists what to fix. Nothing has been written."""


def known_meps():
    """The members a comment delivery may hold: the MEPs and the Commissioners (ids 990001 on, 1_social_media/commissioners.py,
    10 Dec 2026: their comments go the same way as an MEP's)."""
    import sys
    sys.path.insert(0, str(SOCIAL))
    import commissioners
    return (set(pd.read_csv(MEMBER_LIST, usecols=["mep_id"], **READ)["mep_id"].str.strip()) | commissioners.ids()) - {""}


def owners(platform, frame, known=None, videos=None):
    """Each row's mep_id (a Series) for a combined delivery (TikTok, LinkedIn: its mep_id; YouTube: its video's MEP). Any row whose
    MEP isn't known stops the delivery."""
    spec = PLATFORMS[platform]
    known = known_meps() if known is None else known
    if spec["owner"] == "video":
        if videos is None:
            videos = pd.read_csv(VIDEOS, usecols=["post_id", "mep_id"], **READ).drop_duplicates("post_id").set_index("post_id")["mep_id"]
        mep = frame[spec["post"]].map(videos).fillna("")
        bad = frame.loc[~mep.isin(known), spec["post"]]
        if len(bad):
            raise DeliveryError(f"{platform}: {len(bad):,} rows are on videos with no known MEP (add them to {VIDEOS.name} first): "
                                f"{bad.value_counts().head(10).to_dict()}")
        return mep
    if spec["owner"] == "mep_id":
        mep = frame["mep_id"].astype(str).str.strip()
        bad = mep[~mep.isin(known)]
        if len(bad):
            raise DeliveryError(f"{platform}: {len(bad):,} rows have a mep_id that isn't in {MEMBER_LIST.name} (or the Commissioners' list): "
                                f"{bad.value_counts().head(10).to_dict()}")
        return mep
    raise DeliveryError(f"{platform} arrives one account per file: its MEP is found per file (scripts/add_data.find_mep)")


def key_columns(platform):
    spec = PLATFORMS[platform]
    return [spec["post"]] + ([spec["comment"]] if spec["comment"] else [])


def check_delivery(platform, frame):
    """-> (the delivery with exact repeats kept once, how many repeats). One key with two different rows stops it; a row without
    its key stops it."""
    keys = key_columns(platform)
    missing = [k for k in keys if k not in frame.columns]
    if missing:
        raise DeliveryError(f"{platform}: the delivery has no {missing} column")
    empty = frame[(frame[keys] == "").any(axis=1)]
    if len(empty):
        raise DeliveryError(f"{platform}: {len(empty):,} rows without their {' / '.join(keys)}")
    exact = frame.duplicated(keep="first")
    once = frame[~exact]
    if PLATFORMS[platform]["comment"]:
        clash = once[once.duplicated(keys, keep=False)]
        if len(clash):
            raise DeliveryError(f"{platform}: {clash[keys].drop_duplicates().shape[0]:,} keys ({' + '.join(keys)}) appear with different "
                                f"content in the delivery, e.g. {clash[keys].head(3).to_dict('records')}")
    return once.reset_index(drop=True), int(exact.sum())


def merge(platform, stored, delivered, required=None):
    """The stored file with the delivery merged in -> (merged rows, counts). stored may be empty (a new file). The stored file's
    columns and order are kept. required: the columns step 1 reads (a delivery without one stops); another stored column the
    delivery lacks is left empty in its rows and counted (filled_empty). None: every stored column is required."""
    keys = key_columns(platform)
    delivered, repeats = check_delivery(platform, delivered)
    columns = list(stored.columns) if len(stored.columns) else list(delivered.columns)
    if not len(stored.columns):   # a new file: an empty frame with the delivery's columns (Facebook's by-post merge reads them; 10 Dec 2026)
        stored = pd.DataFrame(columns=columns, dtype=str)
    missing = [c for c in columns if c not in delivered.columns]
    needed = [c for c in missing if required is None or c in required or c in keys]
    if needed:
        raise DeliveryError(f"{platform}: the delivery lacks columns the stored file has: {needed[:10]}")
    delivered = delivered.assign(**{c: "" for c in missing})[columns]
    counts = {"delivered": len(delivered), "repeated_in_delivery": repeats, "filled_empty": missing}
    if PLATFORMS[platform]["comment"] is None:   # Facebook: by post
        posts = set(delivered[keys[0]])
        out_rows = stored[stored[keys[0]].isin(posts)]
        kept = stored[~stored[keys[0]].isin(posts)]
        # a delivered post whose comments are exactly the stored ones (same rows, any order) is unchanged, not updated
        def rows_of(frame):
            return {p: sorted(map(tuple, g.to_numpy().tolist())) for p, g in frame.groupby(keys[0])}
        before, after = rows_of(out_rows), rows_of(delivered)
        changed = sum(1 for p in before if before[p] != after.get(p))
        counts.update(posts_changed=changed, posts_unchanged=len(before) - changed)
        counts.update(posts_delivered=len(posts), posts_replaced=int(out_rows[keys[0]].nunique()),
                      posts_new=len(posts - set(stored[keys[0]])) if len(stored) else len(posts),
                      posts_kept=int(kept[keys[0]].nunique()), rows_replaced=len(out_rows), rows_kept=len(kept))
        merged = pd.concat([kept, delivered], ignore_index=True)
        return merged[columns], counts
    if not len(stored):
        counts.update(new=len(delivered), updated=0, unchanged=0, kept=0)
        return delivered.reset_index(drop=True), counts
    s_key = stored[keys].astype(str).agg("\x1f".join, axis=1)
    d_key = delivered[keys].astype(str).agg("\x1f".join, axis=1)
    d_by_key = dict(zip(d_key, delivered.index))
    in_delivery = s_key.isin(d_by_key)
    same = [stored.loc[i].equals(delivered.loc[d_by_key[k]]) for i, k in zip(stored.index[in_delivery], s_key[in_delivery])]
    updated = int(in_delivery.sum()) - sum(same)
    new = delivered[~d_key.isin(set(s_key))]
    # the stored rows in their order, each replaced by its delivered version; then the new rows
    replaced = stored.copy()
    replaced.loc[in_delivery] = delivered.loc[[d_by_key[k] for k in s_key[in_delivery]]].to_numpy()
    merged = pd.concat([replaced, new], ignore_index=True)
    counts.update(new=len(new), updated=updated, unchanged=sum(same), kept=int((~in_delivery).sum()))
    return merged[columns], counts


def member_file(platform, mep_id):
    """The per-MEP file of TikTok, LinkedIn, YouTube."""
    spec = PLATFORMS[platform]
    if spec["unit"] != "mep":
        raise ValueError(f"{platform} keeps one file per account (scripts/add_data.destination)")
    return spec["folder"] / f"{mep_id}.csv"
