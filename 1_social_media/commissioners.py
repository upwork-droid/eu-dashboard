"""The Commissioners as members (9 Dec 2026): ONE list, read by every step that takes their data.

  2_dashboard/data/commissioners.csv   the College (edit it when the College changes): one row per Commissioner, with
                                        mep_id (990001-990027, by protocol order: outside the EP's ids, so a Commissioner is
                                        never taken for an MEP) and their accounts (<platform>_url, a second page in _url_2)
  1_social_media/post_texts.py --commissioners   a post delivery of theirs -> the usual delivery format, each row's member
                                        found from its account link (the name when the link isn't listed: it stops instead)
  scripts/add_posts.py                 takes their posts like an MEP's (merge, post files, topics, dashboard); MAIA leaves
                                        them out until the MAIA step (ids(): the printed MAIA commands skip them)
  2_dashboard/build_map.py             the Commissioners view: their posts counted by account link, over their own period and timeline

The EP member list (All_MEPs/EU_Parliament_all_MEPs_enriched.csv) stays MEPs only: nothing that counts MEPs sees them.
Standard library only (build_map.py runs with plain python3).
"""
import csv
import os
import re
import unicodedata
from urllib.parse import unquote

HERE = os.path.dirname(os.path.abspath(__file__))
LIST = os.path.join(HERE, "..", "2_dashboard", "data", "commissioners.csv")
FIRST_ID = 990001
# own-post platform -> the list's column stem
COLUMN = {"facebook": "facebook", "instagram": "instagram", "x": "x", "youtube": "youtube", "tiktok": "tiktok", "linkedin": "linkedin"}


def rows():
    """The list as dicts (mep_id as text, like the EP list's)."""
    with open(LIST, encoding="utf-8-sig", newline="") as f:
        out = list(csv.DictReader(f))
    bad = [r.get("name") for r in out if not (r.get("mep_id") or "").isdigit() or int(r["mep_id"]) < FIRST_ID]
    if bad:
        raise SystemExit(f"{LIST}: every Commissioner needs a mep_id from {FIRST_ID} on; missing or wrong for {bad}")
    return out


def ids():
    """The Commissioners' mep_ids (text)."""
    return {r["mep_id"] for r in rows()}


def handle(url):
    """An account link in one form: no scheme, www/m./country subdomain, query, trailing slash or @; accents decoded; lower case."""
    u = unicodedata.normalize("NFC", unquote(str(url or ""))).strip().lower()
    u = re.sub(r"^https?://", "", u)
    u = re.sub(r"^(?:www\.|m\.|web\.|[a-z]{2}-[a-z]{2}\.)", "", u)
    return u.split("?")[0].split("#")[0].rstrip("/")


def accounts(platform):
    """handle -> the Commissioner's row, for every account the list gives on the platform (first and second)."""
    stem = COLUMN[platform]
    return {handle(r[c]): r for r in rows() for c in (f"{stem}_url", f"{stem}_url_2") if (r.get(c) or "").strip()}


def fold(name):
    """A name in one form (no accents, lower case, letters only), to tell a Commissioner by name."""
    s = unicodedata.normalize("NFKD", str(name or "")).lower()
    return " ".join(re.sub(r"[^a-z]+", " ", "".join(c for c in s if not unicodedata.combining(c))).split())


def by_name():
    """folded name -> row."""
    return {fold(r["name"]): r for r in rows()}


# ---------------------------------------------------------------------------------------------------------------------------
# The comment analysis (scripts/add_data.py and the steps it runs, 10 Dec 2026): the Commissioners join the MEPs as members there,
# with the MEP list's columns, so their comments go through the same steps and get the same cards. Nothing that counts MEPs reads
# this: the EP member list stays MEPs only, and maia-ingest leaves ids from FIRST_ID on out until MAIA takes the Commissioners.
COMMISSION = "European Commission"   # their "political group" in the comment analysis (the EP group's place on an MEP's card)


def slug(name):
    """The member_id's name part: the same rule as Preprocess_All_Platforms.ipynb's safe_slug."""
    value = unicodedata.normalize("NFKD", str(name or "")).encode("ascii", "ignore").decode("ascii").casefold()
    return re.sub(r"[^a-z0-9]+", "-", value).strip("-")[:55] or "member"


def member_rows():
    """The Commissioners as rows of the MEP list (EU_Parliament_all_MEPs*.csv columns), plus member_id (<slug>-<mep_id>)."""
    out = []
    for r in rows():
        out.append({"mep_id": r["mep_id"], "full_name": r["name"], "country": r.get("member_state", ""),
                    "national_party": r.get("national_party", ""), "political_group": COMMISSION,
                    **{c: (r.get(c) or "").strip() for c in ("facebook_url", "facebook_url_2", "instagram_url", "instagram_url_2",
                                                             "tiktok_url", "x_url", "x_url_2", "linkedin_url", "linkedin_url_2", "youtube_url")},
                    "member_id": f"{slug(r['name'])}-{r['mep_id']}"})
    return out


def role_phrase(mep_id):
    """'Member of the European Commission (Executive Vice-President, …)' for a Commissioner's mep_id, else None (an MEP). The
    comment cards' prompts say it in place of the MEP's 'Member of the European Parliament (MEP)'."""
    r = next((x for x in rows() if x["mep_id"] == str(mep_id)), None)
    if not r:
        return None
    role, pf = r.get("role", ""), r.get("portfolio", "")
    return f"Member of the European Commission ({role if role in pf or role == 'President' else f'{role}, {pf}'})"
