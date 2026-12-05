"""scripts/deliveries.py on made-up rows: the merge never overwrites what a delivery doesn't hold, Facebook merges by post, and
nothing is dropped or guessed. No files are read or written (except the member list for known MEPs, read-only).

  (cd scripts && ../../maia/.venv/bin/python -m pytest test_deliveries.py -q)   (the processing env has no pytest)
"""
import pandas as pd
import pytest

import deliveries as D


def rows(platform, items):
    post, comment = D.PLATFORMS[platform]["post"], D.PLATFORMS[platform]["comment"]
    out = []
    for it in items:
        r = {post: it[0], "text": it[-1]}
        if comment:
            r[comment] = it[1]
        out.append(r)
    cols = [post] + ([comment] if comment else []) + ["text"]
    return pd.DataFrame(out, columns=cols, dtype=str)


def test_merge_by_comment_adds_updates_and_keeps():
    stored = rows("instagram", [("p1", "c1", "old"), ("p1", "c2", "same"), ("p2", "c3", "absent from the delivery")])
    delivered = rows("instagram", [("p1", "c1", "edited"), ("p1", "c2", "same"), ("p3", "c4", "brand new")])
    merged, n = D.merge("instagram", stored, delivered)
    assert n["new"] == 1 and n["updated"] == 1 and n["unchanged"] == 1 and n["kept"] == 1
    assert dict(zip(merged["comment_id"], merged["text"])) == {"c1": "edited", "c2": "same", "c3": "absent from the delivery",
                                                                "c4": "brand new"}


def test_linkedin_same_comment_under_two_posts_stays_two_rows():
    stored = rows("linkedin", [("post", "c1", "on the post"), ("reshare", "c1", "on the reshare")])
    merged, n = D.merge("linkedin", stored, rows("linkedin", [("reshare", "c1", "on the reshare, edited")]))
    assert len(merged) == 2 and n["updated"] == 1 and n["kept"] == 1


def test_facebook_merges_by_post():
    stored = rows("facebook", [("p1", "a"), ("p1", "b"), ("p2", "kept")])
    delivered = rows("facebook", [("p1", "a"), ("p1", "b"), ("p1", "a new comment"), ("p3", "a new post")])
    merged, n = D.merge("facebook", stored, delivered)
    assert sorted(merged[merged.fixed_post_id == "p1"]["text"]) == ["a", "a new comment", "b"]
    assert list(merged[merged.fixed_post_id == "p2"]["text"]) == ["kept"], "a post the delivery doesn't hold is kept"
    assert n["posts_replaced"] == 1 and n["posts_new"] == 1 and n["posts_kept"] == 1 and n["posts_changed"] == 1
    _, again = D.merge("facebook", merged, delivered)
    assert again["posts_changed"] == 0 and again["posts_unchanged"] == 2, "the same delivery twice changes nothing"


def test_one_key_with_two_different_rows_stops():
    clash = rows("tiktok", [("p1", "c1", "one text"), ("p1", "c1", "another text")])
    with pytest.raises(D.DeliveryError, match="different content"):
        D.merge("tiktok", rows("tiktok", []), clash)


def test_exact_repeats_are_kept_once_and_counted():
    merged, n = D.merge("x", rows("x", []), rows("x", [("p1", "c1", "t"), ("p1", "c1", "t")]))
    assert len(merged) == 1 and n["repeated_in_delivery"] == 1


def test_a_row_without_its_key_stops():
    with pytest.raises(D.DeliveryError, match="without their"):
        D.merge("youtube", rows("youtube", []), rows("youtube", [("v1", "", "no comment id")]))


def test_unknown_owner_stops_never_dropped():
    frame = pd.DataFrame({"mep_id": ["1", "999999"], "post_id": ["p", "q"], "comment_id": ["a", "b"]}, dtype=str)
    with pytest.raises(D.DeliveryError, match="999999"):
        D.owners("tiktok", frame, known={"1"})
    videos = pd.Series({"v1": "1"})
    yt = pd.DataFrame({"video_id": ["v1", "v2"], "comment_id": ["a", "b"]}, dtype=str)
    with pytest.raises(D.DeliveryError, match="v2"):
        D.owners("youtube", yt, known={"1"}, videos=videos)
    assert list(D.owners("youtube", yt.iloc[:1], known={"1"}, videos=videos)) == ["1"]


def test_the_merged_file_keeps_the_stored_columns():
    stored = rows("instagram", [("p1", "c1", "t")]).assign(extra="kept column")
    with pytest.raises(D.DeliveryError, match="lacks columns"):
        D.merge("instagram", stored, rows("instagram", [("p2", "c2", "u")]))
    merged, _ = D.merge("instagram", stored, rows("instagram", [("p2", "c2", "u")]).assign(extra="x"))
    assert list(merged.columns) == list(stored.columns)


def test_a_column_step_1_doesnt_read_may_be_missing_and_is_counted():
    stored = rows("instagram", [("p1", "c1", "t")]).assign(collector_meta="m")
    merged, n = D.merge("instagram", stored, rows("instagram", [("p2", "c2", "u")]), required={"post_id", "comment_id", "text"})
    assert n["filled_empty"] == ["collector_meta"] and list(merged["collector_meta"]) == ["m", ""]
    with pytest.raises(D.DeliveryError, match="lacks columns"):
        D.merge("instagram", stored.assign(likes="1"), rows("instagram", [("p2", "c2", "u")]), required={"likes"})

