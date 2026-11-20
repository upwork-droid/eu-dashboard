"""The mix of comment kinds inside every clustered theme, for the dashboard cards (2_dashboard/comment_cards.py).

  ../../6_chatbot/.venv/bin/python theme_kinds.py          (after the clustering and classify_usefulness.py)

For each theme in ../clustering/clusters.csv: how many of its comments the usefulness classifier tagged S (specific), P (generic
support), C (generic criticism), O (other). A theme counts as GENERIC when at least GENERIC_SHARE of its comments are P / C / O;
its kind is the largest of the three. The cards show generic themes as one collapsed row each ("General support and thanks:
6 themes, 45%") and list the specific themes as before. Writes theme_kinds.csv.
"""
import collections
import csv
import glob
import hashlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
CLUSTERING = HERE.parent / "clustering"
GENERIC_SHARE = 0.6
FIELDS = ["member_id", "platform", "cluster_id", "label", "stance", "share", "comments", "specific", "support", "criticism",
          "other", "untagged", "generic"]


def main():
    csv.field_size_limit(10 ** 9)
    kinds = {}
    for f in sorted((HERE / "usefulness_tags").glob("*.csv")):
        with open(f, encoding="utf-8", newline="") as h:
            kinds.update({r["key"]: r["kind"] for r in csv.DictReader(h)})
    mix = collections.defaultdict(collections.Counter)
    for f in glob.glob(str(CLUSTERING / "members" / "*_comments.csv")):
        with open(f, encoding="utf-8-sig", newline="") as h:
            for r in csv.DictReader(h):
                key = hashlib.sha256(f"{r.get('text_original', '')}\x1f{r.get('text_en', '')}".encode()).hexdigest()[:24]
                mix[(r["member_id"], r["cluster_id"])][kinds.get(key, "?")] += 1
    rows, generic = [], collections.Counter()
    with open(CLUSTERING / "clusters.csv", encoding="utf-8-sig", newline="") as h:
        for c in csv.DictReader(h):
            m = mix.get((c["member_id"], c["cluster_id"]), collections.Counter())
            n = sum(m.values())
            gen = {"support": m["P"], "criticism": m["C"], "other": m["O"]}
            is_generic = n > 0 and sum(gen.values()) / n >= GENERIC_SHARE
            kind = max(gen, key=gen.get) if is_generic else ""
            generic[kind or "specific"] += 1
            rows.append({"member_id": c["member_id"], "platform": c["platform"], "cluster_id": c["cluster_id"], "label": c["label"],
                         "stance": c["stance"], "share": c["share"], "comments": n, "specific": m["S"], "support": m["P"],
                         "criticism": m["C"], "other": m["O"], "untagged": m["?"], "generic": kind})
    with open(HERE / "theme_kinds.csv", "w", encoding="utf-8", newline="") as h:
        w = csv.DictWriter(h, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    print(f"{len(rows):,} themes: {dict(generic)} (generic = at least {GENERIC_SHARE:.0%} short support / criticism / other)")
    print(f"written: {HERE / 'theme_kinds.csv'}")


if __name__ == "__main__":
    main()
