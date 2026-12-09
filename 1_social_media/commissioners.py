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
