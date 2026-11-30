"""Each MEP's gender from the European Parliament's own open data (data.europarl.europa.eu, the MEP record's hasGender), for the
MEPs the member sheet has no gender for. Writes 1_social_media/mep_gender.csv (mep_id, gender, ep_code, source: gender is empty
where the Parliament records it as not known, ep_code NKN); build_map.py fills
people.json's gender from it where meps.xlsx leaves it empty, and MAIA takes it from there (members.gender: "women MEPs", women
and men compared). The member sheet itself is never changed.

  python3 mep_gender.py            # fetches only the MEPs not in the file yet (~10 minutes the first time, free, no key)
  python3 mep_gender.py --all      # fetches every MEP again

Standard library only, as build_map.py. Added 30 Nov 2026 (the gender column was empty for all 719 MEPs).
"""
import csv
import json
import os
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "mep_gender.csv")
PEOPLE = os.path.join(HERE, "..", "2_dashboard", "output", "people.json")
API = "https://data.europarl.europa.eu/api/v2/meps/{}?format=application%2Fld%2Bjson"
SOURCE = "https://data.europarl.europa.eu/en/home (MEP record, hasGender)"
# the EU's authority list of sexes (publications.europa.eu/resource/authority/human-sex) -> the word shown; any other code (NKN:
# not known) is kept as ep_code with no gender
WORDS = {"MALE": "Male", "FEMALE": "Female"}
PAUSE = 0.5   # seconds between requests: the service answers 429 (too many requests) to 4 at a time (30 Nov 2026)


def mep_ids():
    p = json.load(open(PEOPLE, encoding="utf-8"))
    items = p.get("people", []) if isinstance(p, dict) else p
    return sorted({str(x["mep"]) for x in items if isinstance(x, dict) and str(x.get("mep") or "").isdigit()}, key=int)


def fetch(mep):
    """-> (gender or "", the Parliament's code), or None when it could not be fetched (tried again on the next run)."""
    err = None
    for attempt in range(5):
        try:
            req = urllib.request.Request(API.format(mep), headers={"Accept": "application/ld+json", "User-Agent": "EU_TPD_dashboard"})
            with urllib.request.urlopen(req, timeout=30) as r:
                d = json.load(r)
            rec = (d.get("data") or [d])[0]
            code = str(rec.get("hasGender") or "").rsplit("/", 1)[-1]
            return WORDS.get(code, ""), code
        except urllib.error.HTTPError as e:
            err = e
            wait = int(e.headers.get("Retry-After") or 0) if e.code == 429 else 0   # the wait the service asks for
            time.sleep(max(wait, 5 * (attempt + 1)))
        except Exception as e:   # noqa: BLE001 - a temporary error: tried again, then left out
            err = e
            time.sleep(5 * (attempt + 1))
    print(f"  {mep}: not fetched ({type(err).__name__} {getattr(err, 'code', '')})")
    return None


def main():
    have = {}
    if os.path.exists(OUT) and "--all" not in sys.argv:
        have = {r["mep_id"]: r for r in csv.DictReader(open(OUT, encoding="utf-8")) if r.get("ep_code")}
    ids = mep_ids()
    todo = [m for m in ids if m not in have]
    print(f"{len(ids)} MEPs, {len(have)} already in the file, fetching {len(todo)} from the European Parliament's open data ...")
    for i, mep in enumerate(todo, 1):   # one at a time: a public service
        got = fetch(mep)
        if got:
            have[mep] = {"mep_id": mep, "gender": got[0], "ep_code": got[1], "source": SOURCE}
        if i % 100 == 0:
            print(f"  {i} of {len(todo)}", flush=True)
        time.sleep(PAUSE)
    with open(OUT, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["mep_id", "gender", "ep_code", "source"])
        w.writeheader()
        for m in sorted(have, key=int):
            w.writerow(have[m])
    counts = {}
    for r in have.values():
        counts[r["gender"] or "not known"] = counts.get(r["gender"] or "not known", 0) + 1
    missing = [m for m in ids if m not in have]
    print(f"-> {OUT}: {len(have)} MEPs {counts}" + (f"; not fetched: {len(missing)} (run again)" if missing else ""))


if __name__ == "__main__":
    main()
