"""Combines the research (research/*.json) with the three independent fact-checks (fact_check/checker_*.json) into:
  review.csv / review.xlsx   one row per fact: value, sources, the three verdicts, status
  member_states.json         the facts MAIA may use: accepted ones as researched, the rest only after review
Status: accepted = at least two checkers confirmed it with a source and none found it wrong; review = any 'wrong' or
'partly', or fewer than two sourced confirmations (then a person decides, using the checkers' corrections and sources).
A 'confirmed' that cites no source shows as 'confirmed (no source)' and doesn't count: a checker's own knowledge isn't a check.
Facts in review are then settled in reconcile/output_*.json (the checkers' agreed corrections applied after opening their
sources; disagreements re-checked): status 'corrected', 'accepted after re-check' or 'unverified' (not used by MAIA).
Run:  ~/miniconda3/envs/profile_analysis/bin/python country_context/merge_checks.py
"""
import glob
import json
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent


def facts(doc, prefix=""):
    for key, value in doc.items():
        name = f"{prefix}{key}"
        if isinstance(value, dict) and "value" in value:
            yield name, value
        elif isinstance(value, dict):
            yield from facts(value, name + ".")


research = {Path(f).stem: json.load(open(f, encoding="utf-8")) for f in sorted(glob.glob(str(HERE / "research" / "*.json")))}
checks = {}
for f in sorted(glob.glob(str(HERE / "fact_check" / "checker_*.json"))):
    doc = json.load(open(f, encoding="utf-8"))
    n = str(doc.get("checker", Path(f).stem.split("_")[-1]))
    for v in doc.get("verdicts", []):
        checks.setdefault((v.get("file"), v.get("field")), {})[n] = v
checkers = sorted({n for c in checks.values() for n in c})
settled = {}
for f in sorted(glob.glob(str(HERE / "reconcile" / "output_*.json"))):
    for item in json.load(open(f, encoding="utf-8")):
        settled[(item.get("file"), item.get("field"))] = item

rows = []
for code, doc in research.items():
    for field, fact in facts(doc):
        row = {"file": code, "field": field, "value": fact.get("value", ""), "sources": " | ".join(fact.get("sources", [])),
               "source_date": fact.get("source_date", ""), "confidence": fact.get("confidence", ""), "note": fact.get("note", "")}
        verdicts = checks.get((code, field), {})
        for n in checkers:
            v = verdicts.get(n, {})
            verdict = v.get("verdict", "missing")
            if verdict == "confirmed" and not [x for x in v.get("sources") or [] if str(x).strip()]:
                verdict = "confirmed (no source)"
            v["verdict"] = verdict
            row[f"checker_{n}"] = verdict
            row[f"checker_{n}_correction"] = v.get("correct_value", "")
            row[f"checker_{n}_note"] = v.get("note", "")
        said = [verdicts.get(n, {}).get("verdict", "missing") for n in checkers]
        unknown = str(row["value"]).strip().lower() == "unknown"
        row["status"] = ("unknown" if unknown else
                         "accepted" if said.count("confirmed") >= 2 and not any(s in ("wrong", "partly") for s in said) else "review")
        done = settled.get((code, field)) if row["status"] == "review" else None
        row["final_value"], row["basis"], row["settled_note"] = "", "", ""
        if done:
            basis = str(done.get("basis", "")).strip()
            row["final_value"], row["basis"], row["settled_note"] = done.get("final_value", ""), basis, done.get("note", "")
            row["status"] = ("unverified" if basis == "unverified" else
                             "corrected" if basis == "agreed correction" else "accepted after re-check")
        rows.append(row)

table = pd.DataFrame(rows)
table.to_csv(HERE / "review.csv", index=False, encoding="utf-8-sig")
verdict_cols = [f"checker_{n}" for n in checkers]
def reason(row):
    said = [row[c] for c in verdict_cols]
    flagged = sum(s in ("partly", "wrong") for s in said)
    if "wrong" in said:
        return f"found wrong ({flagged} of {len(said)} flag it)"
    if "partly" in said:
        return f"partly right ({flagged} of {len(said)} flag it)"
    return f"only {said.count('confirmed')} sourced confirmation(s)"
if len(table):
    table.insert(2, "reason", [reason(r) if r["status"] == "review" else "" for _, r in table.iterrows()])
    table.to_csv(HERE / "review.csv", index=False, encoding="utf-8-sig")
try:   # sheets: what to look at first, then the rest
    with pd.ExcelWriter(HERE / "review.xlsx") as xl:
        changed = table[table["status"].isin(["corrected", "accepted after re-check", "unverified"])]
        changed[["file", "field", "status", "value", "final_value", "basis", "settled_note", "reason"]] \
            .to_excel(xl, sheet_name="settled", index=False)
        todo = table[table["status"] == "review"].copy()
        todo["agreed"] = todo["reason"].str.extract(r"\((\d) of")[0].fillna("0").astype(int)
        todo.sort_values(["agreed", "file", "field"], ascending=[False, True, True]).drop(columns="agreed") \
            .to_excel(xl, sheet_name="to review", index=False)
        table[table["status"] == "unknown"].to_excel(xl, sheet_name="unknown", index=False)
        table[table["status"] == "accepted"].to_excel(xl, sheet_name="accepted", index=False)
except Exception as error:   # noqa: BLE001 (openpyxl missing: the CSV is enough)
    print("no xlsx:", error)

accepted = {}
for code, doc in research.items():
    keep = json.loads(json.dumps(doc))
    status = {r["field"]: r["status"] for r in rows if r["file"] == code}
    def mark(d, prefix=""):
        for key, value in d.items():
            name = f"{prefix}{key}"
            if isinstance(value, dict) and "value" in value:
                value["status"] = status.get(name, "review")
                done = settled.get((code, name))
                if done and value["status"] in ("corrected", "accepted after re-check", "unverified"):
                    value["researched_value"] = value["value"]
                    for k in ("final_value", "sources", "source_date", "confidence"):
                        if done.get(k):
                            value["value" if k == "final_value" else k] = done[k]
                    value["settled_note"] = done.get("note", "")
            elif isinstance(value, dict):
                mark(value, name + ".")
    mark(keep)
    accepted[code] = keep
json.dump(accepted, open(HERE / "member_states.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(f"{len(rows)} facts from {len(research)} files, {len(checkers)} checkers:",
      table["status"].value_counts().to_dict() if len(table) else {})
