"""Which MEPs have more than one account on a platform, and how active each account is (4 Dec 2026). Read-only.

An MEP's second account can show up in four places, and a check must look at all of them (Dainius ŽALIMAS's personal Facebook
profile was in none of the data yet, only in a delivery waiting in Downloads): the member list (<platform>_url, _url_2), the comment
data, the own-post data, and deliveries not added yet. Accounts are matched by their link (the pipeline's own rules: add_data.handle),
never by the name written in the rows.

  ~/miniconda3/envs/profile_analysis/bin/python scripts/audit_accounts.py --pending ~/Downloads --out /private/tmp/accounts_audit.csv

Per MEP, platform and account: where it was found; its own posts (all, and in the period), first and last post; the comments it
received in the data; a delivery waiting for it. Printed: every MEP with two or more accounts on a platform, and every account the
data has that the member list doesn't (or the other way round).
"""
import argparse
import glob
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
SOCIAL = ROOT / "1_social_media"
sys.path.insert(0, str(ROOT / "scripts"))
from add_data import PLATFORMS as DELIVERY, handle, name_key, platform_of  # noqa: E402

READ = dict(dtype=str, keep_default_na=False, encoding="utf-8-sig")
LIST_COLUMNS = {"facebook": ["facebook_url", "facebook_url_2"], "instagram": ["instagram_url", "instagram_url_2"],
                "x": ["x_url", "x_url_2"], "linkedin": ["linkedin_url", "linkedin_url_2"], "youtube": ["youtube_url", "youtube_url_2"],
                "tiktok": ["tiktok_url"]}
POSTS = {"facebook": "all_fb_profiles_posts.csv", "instagram": "all_ig_profiles_posts.csv", "x": "all_X_profiles_posts.csv",
         "tiktok": "all_tiktok_profiles_posts.csv", "youtube": "all_profiles_yt_videos.csv", "linkedin": "all_linkedin_profiles_posts.csv"}


def key(platform, value):
    """One key per account, however a source wrote it: "@sergio.berlato" (TikTok posts) = "sergio.berlato" (comments); LinkedIn's
    "bal%c3%a1zs-orb%c3%a1n" = "balázs-orbán"; then the pipeline's own link rules (add_data.handle)."""
    from urllib.parse import unquote
    v = unquote(str(value or "").strip())
    v = handle(v) if v else ""
    return v.lstrip("@").strip()


def member_list():
    meps = pd.read_csv(SOCIAL / "All_MEPs" / "EU_Parliament_all_MEPs.csv", **READ)
    rows = []
    for _, m in meps.iterrows():
        for platform, cols in LIST_COLUMNS.items():
            for c in cols:
                if c in meps.columns and m[c].strip():
                    rows.append({"mep_id": m["mep_id"], "platform": platform, "account": key(platform, m[c]), "link": m[c].strip(),
                                 "in_member_list": c})
    return meps, pd.DataFrame(rows)


def posts():
    out = []
    for platform, name in POSTS.items():
        path = SOCIAL / name
        if not path.is_file():
            continue
        cols = pd.read_csv(path, nrows=0, **READ).columns
        url_col = next((c for c in ("source_url", "profile_url", "channel_url") if c in cols), None)
        if "mep_id" not in cols or not url_col:
            print(f"(posts: {name} has no mep_id / account column; skipped)")
            continue
        use = ["mep_id", url_col, "post_created_at_utc"] + (["Fit in period"] if "Fit in period" in cols else [])
        p = pd.read_csv(path, usecols=lambda c: c in use, **READ)
        p["account"] = p[url_col].map(lambda v: key(platform, v))
        in_period = p["Fit in period"].str.strip().str.lower().isin(["y", "true", "1", "yes"]) if "Fit in period" in p.columns else pd.Series(True, index=p.index)
        g = p.assign(in_period=in_period).groupby(["mep_id", "account"]).agg(
            posts=("post_created_at_utc", "size"), posts_in_period=("in_period", "sum"),
            first_post=("post_created_at_utc", "min"), last_post=("post_created_at_utc", "max"), link=(url_col, "first")).reset_index()
        g["platform"] = platform
        out.append(g)
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame()


def comments(meps):
    """Comments received, per MEP and account, from the comment data each platform's step 1 reads."""
    by_name = {name_key(n): i for n, i in zip(meps["full_name"], meps["mep_id"])}
    list_keys = {}
    for platform, cols in LIST_COLUMNS.items():
        for _, m in meps.iterrows():
            for c in cols:
                if c in meps.columns and m[c].strip():
                    list_keys[(platform, key(platform, m[c]))] = m["mep_id"]
    specs = {   # platform -> (files, mep column or None, account column)
        "facebook": (glob.glob(str(SOCIAL / "FB_translated_comments" / "members_posts_translated" / "*.csv")), None, "group_source_url"),
        "instagram": (glob.glob(str(SOCIAL / "IG_translated_comments" / "members_posts_translated_MEP" / "*_comments.csv")), "mep_id", "post_username"),
        "x": (glob.glob(str(SOCIAL / "X_translated_comments" / "X_members_comments_translated" / "*.csv")), "mep_id", "source_url"),
        "tiktok": (glob.glob(str(SOCIAL / "TT_translated_comments" / "members" / "*.csv")), "mep_id", "video_author_username"),
        "linkedin": (glob.glob(str(SOCIAL / "LI_translated_comments" / "members" / "*.csv")), "mep_id", "profile_url"),
        "youtube": (glob.glob(str(SOCIAL / "YT_translated_comments" / "members" / "*.csv")), None, "source_profile_url"),
    }
    out = []
    for platform, (files, mep_col, acct_col) in specs.items():
        for f in files:
            cols = pd.read_csv(f, nrows=0, **READ).columns
            use = [c for c in (mep_col, acct_col, "Full name (English)") if c and c in cols]
            if acct_col not in cols:
                continue
            d = pd.read_csv(f, usecols=use, **READ)
            d["account"] = d[acct_col].map(lambda v: key(platform, v))
            if platform == "youtube":   # the file is the MEP's (split_per_mep.py: <mep_id>.csv)
                d["mep_id"] = Path(f).stem
            elif mep_col is None:   # Facebook: the account's MEP in the member list, else the name in the rows
                d["mep_id"] = [list_keys.get(("facebook", a)) or by_name.get(name_key(n), "?")
                               for a, n in zip(d["account"], d.get("Full name (English)", pd.Series("", index=d.index)))]
            g = d.groupby(["mep_id", "account"]).agg(comments=("account", "size"), link=(acct_col, "first")).reset_index()
            g["platform"], g["comment_file"] = platform, Path(f).name
            out.append(g)
    c = pd.concat(out, ignore_index=True)
    return c.groupby(["mep_id", "platform", "account"]).agg(comments=("comments", "sum"), link=("link", "first"),
                                                             comment_files=("comment_file", lambda s: "; ".join(sorted(set(s))))).reset_index()


def pending(folder, meps):
    """Deliveries not added yet: one-account comment files (Facebook, Instagram, X) in `folder`, by their account link."""
    rows = []
    for f in sorted(Path(folder).expanduser().glob("*.csv")):
        try:
            head = pd.read_csv(f, nrows=200, **READ)
            platform = platform_of(head.columns, f)
        except BaseException:   # noqa: BLE001 - not a comment delivery (platform_of stops on an unknown file)
            continue
        col = {"facebook": "group_source_url", "instagram": "post_username", "x": "source_url"}.get(platform)
        if not col or col not in head.columns:
            continue
        accounts = {key(platform, v) for v in head[col] if str(v).strip()}
        name = head["Full name (English)"].iloc[0] if "Full name (English)" in head.columns and len(head) else ""
        mep = head["mep_id"].iloc[0] if "mep_id" in head.columns and len(head) else ""
        for a in accounts:
            rows.append({"platform": platform, "account": a, "pending_file": f.name, "pending_mep_id": mep, "pending_name": name})
    return pd.DataFrame(rows)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--pending", type=Path, help="a folder of deliveries not added yet (e.g. ~/Downloads)")
    ap.add_argument("--out", type=Path, required=True, help="the full table (CSV)")
    a = ap.parse_args()
    meps, listed = member_list()
    names = dict(zip(meps["mep_id"], meps["full_name"]))
    p, c = posts(), comments(meps)
    allk = pd.concat([listed[["mep_id", "platform", "account"]], p[["mep_id", "platform", "account"]],
                      c[["mep_id", "platform", "account"]]]).drop_duplicates()
    t = allk.merge(listed.groupby(["mep_id", "platform", "account"]).agg(in_member_list=("in_member_list", "first"),
                                                                       list_link=("link", "first")).reset_index(), how="left") \
            .merge(p.drop(columns=["link"]), how="left").merge(c, how="left")
    if a.pending:
        pend = pending(a.pending, meps)
        if len(pend):
            hit = pend.merge(t[["platform", "account", "mep_id"]].drop_duplicates(), how="left")
            new = hit[hit["mep_id"].isna()]
            # a pending account not seen anywhere: its MEP from the delivery's own mep_id or name
            by_name = {name_key(n): i for n, i in zip(meps["full_name"], meps["mep_id"])}
            new = new.assign(mep_id=[m or by_name.get(name_key(n), "?") for m, n in zip(new["pending_mep_id"], new["pending_name"])])
            t = pd.concat([t, new[["mep_id", "platform", "account"]]], ignore_index=True).drop_duplicates(["mep_id", "platform", "account"])
            t = t.merge(pend[["platform", "account", "pending_file"]].groupby(["platform", "account"]).agg(
                pending_file=("pending_file", lambda s: "; ".join(sorted(set(s))))).reset_index(), how="left")
    t["name"] = t["mep_id"].map(names).fillna("?")
    for col in ("posts", "posts_in_period", "comments"):
        t[col] = pd.to_numeric(t.get(col), errors="coerce").fillna(0).astype(int)
    t = t.sort_values(["name", "platform", "posts"], ascending=[True, True, False])
    a.out.parent.mkdir(parents=True, exist_ok=True)
    t.to_csv(a.out, index=False)

    multi = t.groupby(["mep_id", "platform"])["account"].nunique()
    multi = multi[multi > 1]
    print(f"{len(multi)} MEP/platform pairs with two or more accounts (any source):\n")
    for (mep, platform), _ in multi.items():
        rows = t[(t.mep_id == mep) & (t.platform == platform)]
        print(f"{names.get(mep, mep)} ({mep}) · {platform}")
        for _, r in rows.iterrows():
            where = ", ".join(x for x in (f"member list {r.get('in_member_list')}" if isinstance(r.get("in_member_list"), str) else "",
                                          "posts" if r["posts"] else "", "comments" if r["comments"] else "",
                                          f"waiting: {r.get('pending_file')}" if isinstance(r.get("pending_file"), str) else "") if x)
            print(f"   {r['account'][:60]:60} posts {r['posts']:>5,} (in period {r['posts_in_period']:>5,}) · comments {r['comments']:>7,} · "
                  f"{str(r.get('first_post') or '')[:10]}–{str(r.get('last_post') or '')[:10]} · {where}")
        print()
    gaps = t[t["in_member_list"].isna() & ((t["posts"] > 0) | (t["comments"] > 0))]
    print(f"{len(gaps)} accounts in the data but not in the member list; "
          f"{int((t['in_member_list'].notna() & (t['posts'] == 0) & (t['comments'] == 0)).sum())} in the member list with no data. Full table: {a.out}")


if __name__ == "__main__":
    main()
