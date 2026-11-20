"""Step 1's repeat rule, shared by Preprocess_All_Platforms.ipynb (section 6) and scripts/redo_repeats.py.

The same English comment under the same MEP counts once (letters and digits only, case ignored). The copy kept is a top-level
comment where there is one (step 3 drops replies), then the most liked, then the first. repeat_copies = how many copies the
MEP got (the kept one included) and repeat_likes_total = their likes together, so the volume of a repeated comment is kept.
"""
import unicodedata

import pandas as pd

REPEAT_COLUMNS = ["repeat_copies", "repeat_likes_total"]


def text_key(text):
    return "".join(c for c in unicodedata.normalize("NFKC", str(text)).casefold() if c.isalnum())


def mark_repeats(member_id, text_en, likes, is_top_level, eligible):
    """All arguments are Series on one index (is_top_level and eligible boolean). Returns (repeated, copies, likes_total):
    repeated = the copies to set aside; copies / likes_total as text, '' where the row is not eligible."""
    eligible = eligible.astype(bool)
    rows = pd.DataFrame({
        "member_id": member_id[eligible],
        "key": text_en[eligible].map(text_key),
        "top": is_top_level[eligible].astype(bool),
        "likes": pd.to_numeric(likes[eligible], errors="coerce").fillna(0).astype("int64"),
    })
    repeated = (rows.sort_values(["top", "likes"], ascending=False, kind="stable")
                .duplicated(["member_id", "key"]).reindex(member_id.index, fill_value=False))
    group = rows.groupby(["member_id", "key"], sort=False)
    copies = group["key"].transform("size").astype(str).reindex(member_id.index, fill_value="")
    likes_total = group["likes"].transform("sum").astype(str).reindex(member_id.index, fill_value="")
    return repeated, copies, likes_total
