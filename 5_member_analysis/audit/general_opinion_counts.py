"""Counts of comment kinds per member and platform over EVERY comment the pipeline can select (in the period, not a nested
reply), not only the capped selection: the "general opinion" behind the clustered themes.

  ../../../IG_FB_YT_politican_analysis/6_chatbot/.venv/bin/python general_opinion_counts.py

Reads eligible/<platform>.csv and the kinds from classify_usefulness.py (usefulness_tags/<platform>.csv):
S = specific, P = generic support, C = generic criticism, O = other. Writes general_opinion_by_member.csv
(member_id = analysis_id, platform, comments, specific, support, criticism, other, untagged) and prints totals per platform.
"""
import collections
import csv
import hashlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
TEXT = {"x": ("comment_text", "translated_text"), "instagram": ("comment_text", "translated_text"),
        "youtube": ("comment", "translated_text"), "facebook": ("text", "translated_comment")}
NAMES = {"S": "specific", "P": "support", "C": "criticism", "O": "other"}


def main():
    csv.field_size_limit(10 ** 9)
    out_rows, totals = [], {}
    for p, (ja, en) in TEXT.items():
        tags_path = HERE / "usefulness_tags" / f"{p}.csv"
        kinds = {}
        if tags_path.exists():
            with open(tags_path, encoding="utf-8", newline="") as f:
                kinds = {r["key"]: r["kind"] for r in csv.DictReader(f)}
        per = collections.defaultdict(collections.Counter)
        with open(HERE / "eligible" / f"{p}.csv", encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                key = hashlib.sha256(f"{r.get(ja, '')}\x1f{r.get(en, '')}".encode()).hexdigest()[:24]
                c = per[r["member_id"]]
                c["comments"] += 1
                c[NAMES.get(kinds.get(key), "untagged")] += 1
        tot = collections.Counter()
        for mid, c in sorted(per.items()):
            out_rows.append({"member_id": mid, "platform": p, **{k: c[k] for k in
                             ("comments", "specific", "support", "criticism", "other", "untagged")}})
            tot.update(c)
        totals[p] = tot
    with open(HERE / "general_opinion_by_member.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out_rows[0]))
        w.writeheader()
        w.writerows(out_rows)
    print(f"{'':10} {'comments':>9} {'specific':>16} {'support':>16} {'criticism':>16} {'other':>14} {'untagged':>9}")
    for p, t in totals.items():
        n = t["comments"] or 1
        print(f"{p:10} {t['comments']:>9,} " + " ".join(f"{t[k]:>8,} ({100 * t[k] / n:>3.0f}%)" for k in
              ("specific", "support", "criticism", "other")) + f" {t['untagged']:>9,}")
    print(f"\nwritten: {HERE / 'general_opinion_by_member.csv'} ({len(out_rows)} member-platform rows)")


if __name__ == "__main__":
    main()
