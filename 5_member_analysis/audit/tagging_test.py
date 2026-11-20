"""Speed and quality test for step 2 (comment tags) before the full run: 1,000 usable comments (200 per platform), tagged by
several gpt-6-luna setups on ICA (free), every call logged.

  ~/miniconda3/envs/profile_analysis/bin/python 5_member_analysis/audit/tagging_test.py run      (from EU_TPD_dashboard)
  ~/miniconda3/envs/profile_analysis/bin/python 5_member_analysis/audit/tagging_test.py score    (after hand-labelling)

run   draws the test set (tagging_test/test_set.csv, fixed seed), tags it with every setup in SETUPS that has no saved
      result yet (setups already in results.xlsx are reused, so new setups can be added and run alone), writes
      tagging_test/results.xlsx (speed per setup, agreement with the Japan-style baseline, every comment's tags) and
      tagging_test/hand_labels_200.xlsx: 200 of the comments without any tags, for you to label (kind and stance).
score compares every setup with your hand labels.
Logs: tagging_test/api_calls.jsonl (one line per call: setup, comments, seconds, tokens, status, error).

Tags: kind S specific / P generic support / C generic criticism / O other (as in Japan) + stance toward the MEP
(+ for, - against, 0 neither / mixed / about someone else).
"""
import argparse
import asyncio
import json
import random
import re
import statistics
import sys
import time
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from comment_tags import KINDS, MODEL, SYSTEM, STANCES, clip, client, error_text, parse  # noqa: E402  (shared with tag_comments.py)
ROOT = HERE.parent.parent                       # EU_TPD_dashboard
if ROOT.name != "EU_TPD_dashboard":
    sys.exit(f"not inside EU_TPD_dashboard: {ROOT}")
OUT = HERE / "tagging_test"
CLEANED = ROOT / "1_social_media" / "cleaned_comments"
TEXT = {"facebook": ("text", "translated_comment"), "instagram": ("text", "translated_comment"),
        "x": ("text", "translated_comment"), "tiktok": ("comment", "translated_text"),
        "youtube": ("comment", "translated_text")}
PER_PLATFORM, HAND = 200, 200


# name: (reasoning_effort or None = the model's default, comments per call, include the original text)
SETUPS = {
    "japan_style": (None, 40, True),         # what Japan ran (on ICA: no reasoning setting, 40 per call, original + English)
    "low_40": ("low", 40, True),
    "low_100": ("low", 100, True),
    "low_100_en": ("low", 100, False),
    "low_40_again": ("low", 40, True),        # the same setup twice: how much luna disagrees with itself
    "minimal_40": ("minimal", 40, True),
    "none_40": ("none", 40, True),
}
WORKERS_FULL_RUN = 30   # for the time estimate: comments per second ~ workers x comments per call / seconds per call
BASELINE = "japan_style"
WORKERS = 20
LOG = OUT / "api_calls.jsonl"












def draw_test_set():
    path = OUT / "test_set.csv"
    if path.exists():
        return pd.read_csv(path, dtype=str, keep_default_na=False)
    parts = []
    for p, (orig, en) in TEXT.items():
        f = pd.read_csv(CLEANED / f"{p}_comments_cleaned.csv", dtype=str, keep_default_na=False, encoding="utf-8-sig",
                        usecols=["member_id", "is_top_level", orig, en])
        f = f[f["is_top_level"] == "True"].sample(PER_PLATFORM, random_state=7)
        parts.append(pd.DataFrame({"platform": p, "member_id": f["member_id"].values,
                                   "original": f[orig].values, "english": f[en].values}))
        print(f"  test set: {p} drawn", flush=True)
    tests = pd.concat(parts, ignore_index=True)
    tests.insert(0, "n", range(1, len(tests) + 1))
    OUT.mkdir(exist_ok=True)
    tests.to_csv(path, index=False)
    return tests




async def check_connection():
    """One one-comment call before the setups: a wrong key, URL or quota stops the run here, with ICA's reply."""
    try:
        async with client() as cl:   # closed here, so no "Event loop is closed" warning at exit
            r = await cl.chat.completions.create(model=MODEL, messages=[{"role": "system", "content": SYSTEM},
                                                                       {"role": "user", "content": "1. EN: Bravo!"}])
        print(f"connection check: ok ({MODEL} replied {(r.choices[0].message.content or '')[:40]!r})", flush=True)
    except Exception as e:   # noqa: BLE001
        sys.exit(f"connection check failed, nothing run: {error_text(e)}")




async def tag_batch(cl, sem, setup, items, log):
    effort, _, with_original = SETUPS[setup]
    user = "\n".join(f"{i + 1}. ORIGINAL: {clip(o)} | EN: {clip(e)}" if with_original and clip(o) != clip(e)
                     else f"{i + 1}. EN: {clip(e)}" for i, (o, e) in enumerate(items))
    kw = {"reasoning_effort": effort} if effort else {}
    async with sem:
        for attempt in range(5):
            t0, entry = time.time(), {"setup": setup, "comments": len(items), "attempt": attempt + 1}
            try:
                r = await cl.chat.completions.create(model=MODEL, messages=[{"role": "system", "content": SYSTEM},
                                                                           {"role": "user", "content": user}], **kw)
                usage = r.usage
                details = getattr(usage, "completion_tokens_details", None) if usage else None
                entry.update(seconds=round(time.time() - t0, 2), status="ok",
                             input_tokens=getattr(usage, "prompt_tokens", None),
                             output_tokens=getattr(usage, "completion_tokens", None),
                             reasoning_tokens=getattr(details, "reasoning_tokens", None) if details else None)
                labels = parse(r.choices[0].message.content, len(items))
                if labels:
                    log(entry)
                    return labels
                entry.update(status="unreadable", reply=(r.choices[0].message.content or "")[:200])
            except Exception as e:   # noqa: BLE001
                code = getattr(e, "status_code", None)
                entry.update(seconds=round(time.time() - t0, 2), status=f"error {code or type(e).__name__}",
                             error=error_text(e))
                if code in (400, 401, 403, 404):   # a setting the endpoint refuses: no point retrying
                    log(entry)
                    return [None] * len(items)
            log(entry)
            await asyncio.sleep(min(60, 5 * 2 ** attempt))
    return [None] * len(items)


async def run_setup(setup, tests):
    _, per_call, _ = SETUPS[setup]
    cl, sem = client(), asyncio.Semaphore(WORKERS)
    calls = []

    def log(entry):
        calls.append(entry)
        with open(LOG, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"time": time.strftime("%H:%M:%S"), **entry}) + "\n")

    items = list(zip(tests["original"], tests["english"]))
    batches = [items[i:i + per_call] for i in range(0, len(items), per_call)]
    t0 = time.time()
    out = await asyncio.gather(*(tag_batch(cl, sem, setup, b, log) for b in batches))
    wall = time.time() - t0
    await cl.close()
    labels = [x for b in out for x in b]
    ok = [c for c in calls if c["status"] == "ok"]
    return labels, {
        "setup": setup, "reasoning": SETUPS[setup][0] or "model default", "comments per call": per_call,
        "original text": "yes" if SETUPS[setup][2] else "no (English only)",
        "tagged": sum(x is not None for x in labels), "failed": sum(x is None for x in labels),
        "seconds": round(wall, 1), "comments per second": round(sum(x is not None for x in labels) / wall, 1),
        "median s per call": round(statistics.median([c["seconds"] for c in ok]), 1) if ok else None,
        "retries / errors": sum(c["status"] != "ok" for c in calls),
        "first error": next((c.get("error") or c.get("reply") for c in calls if c["status"] != "ok"), ""),
        "input tokens per comment": round(sum(c["input_tokens"] or 0 for c in ok) / max(1, sum(c["comments"] for c in ok)), 1),
        "output tokens per comment": round(sum(c["output_tokens"] or 0 for c in ok) / max(1, sum(c["comments"] for c in ok)), 1),
        "reasoning tokens per comment": round(sum(c["reasoning_tokens"] or 0 for c in ok) / max(1, sum(c["comments"] for c in ok)), 1),
    }


def run(_):
    OUT.mkdir(exist_ok=True)
    tests = draw_test_set()
    results = OUT / "results.xlsx"
    summary = {}
    if results.exists():   # reuse the setups already run
        saved = pd.read_excel(results, sheet_name=None, dtype=str)
        done = saved["every_comment"].fillna("")
        for setup in SETUPS:
            if setup in done.columns and done[setup].ne("").any():   # a setup where every call failed runs again
                tests[setup] = done[setup].values
        for row in saved["speed_and_agreement"].fillna("").to_dict("records"):
            if row["setup"] in tests.columns:
                summary[row["setup"]] = row
    if any(setup not in tests.columns for setup in SETUPS):
        asyncio.run(check_connection())
    for setup in SETUPS:
        if setup in tests.columns:
            continue
        print(f"{setup}: tagging {len(tests):,} comments ...", flush=True)
        labels, stats = asyncio.run(run_setup(setup, tests))
        tests[setup] = [x or "" for x in labels]
        summary[setup] = stats
        print("   " + ", ".join(f"{k} {v}" for k, v in stats.items() if k not in ("setup", "first error"))
              + (f" | first error: {str(stats['first error'])[:150]}" if stats["first error"] else ""), flush=True)
    base = tests[BASELINE]
    rows = []
    for setup in SETUPS:
        s = {k: v for k, v in summary[setup].items() if "agrees" not in k and "(h)" not in k and "estimated" not in k}
        both = (tests[setup] != "") & (base != "")
        s["kind agrees with japan_style"] = f"{(tests.loc[both, setup].str[0] == base[both].str[0]).mean():.0%}"
        s["stance agrees with japan_style"] = f"{(tests.loc[both, setup].str[1] == base[both].str[1]).mean():.0%}"
        per_call, seconds = float(SETUPS[setup][1]), pd.to_numeric(s.get("median s per call"), errors="coerce")
        rate = WORKERS_FULL_RUN * per_call / seconds if seconds and seconds == seconds else 0
        s[f"estimated comments/s at {WORKERS_FULL_RUN} workers"] = round(rate)
        s["estimated hours: all 16.2M"] = round(16_213_934 / rate / 3600, 1) if rate else ""
        s["estimated hours: 3,000 per MEP (2.73M)"] = round(2_729_193 / rate / 3600, 1) if rate else ""
        rows.append(s)
    if {"low_40", "low_40_again"} <= set(tests.columns):
        again = (tests["low_40"] != "") & (tests["low_40_again"] != "")
        print(f"low_40 vs the same setup again: kind "
              f"{(tests.loc[again, 'low_40'].str[0] == tests.loc[again, 'low_40_again'].str[0]).mean():.0%}, stance "
              f"{(tests.loc[again, 'low_40'].str[1] == tests.loc[again, 'low_40_again'].str[1]).mean():.0%} the same")
    summary = pd.DataFrame(rows)
    mix = pd.DataFrame({s: tests[s].str[0].value_counts(normalize=True).round(3) for s in SETUPS}).fillna(0)
    stance = pd.DataFrame({s: tests[s].str[1].value_counts(normalize=True).round(3) for s in SETUPS}).fillna(0)
    with pd.ExcelWriter(results, engine="openpyxl") as w:
        summary.to_excel(w, sheet_name="speed_and_agreement", index=False)
        mix.to_excel(w, sheet_name="kind_shares")
        stance.to_excel(w, sheet_name="stance_shares")
        tests.to_excel(w, sheet_name="every_comment", index=False)
    hand_path = OUT / "hand_labels_200.xlsx"
    if not hand_path.exists():   # never overwrite labels you have started
        hand = tests.groupby("platform").sample(HAND // len(TEXT), random_state=11)
        hand[["n", "platform", "original", "english"]].assign(your_kind="", your_stance="").to_excel(hand_path, index=False)
    print(summary.drop(columns=["first error"]).T.to_string())
    print(f"\nwritten: {results}\nto label: {hand_path} (your_kind S/P/C/O, your_stance + / - / 0), then: score")


def score(_):
    hand = pd.read_excel(OUT / "hand_labels_200.xlsx", dtype=str).fillna("")
    hand = hand[hand["your_kind"].str.strip().str.upper().isin(list(KINDS))]
    if hand.empty:
        sys.exit("no labels in hand_labels_200.xlsx yet (your_kind S/P/C/O)")
    tests = pd.read_excel(OUT / "results.xlsx", sheet_name="every_comment", dtype=str).fillna("")
    j = hand.merge(tests, on="n", suffixes=("", "_t"))
    k, s = j["your_kind"].str.strip().str.upper(), j["your_stance"].str.strip()
    rows = []
    for setup in SETUPS:
        tag = j[setup]
        rows.append({"setup": setup, "labelled": len(j), "kind agrees with you": f"{(tag.str[0] == k).mean():.0%}",
                     "stance agrees with you": f"{(tag.str[1] == s).mean():.0%}" if s.ne("").any() else "",
                     "specific (S) found": f"{((tag.str[0] == 'S') & (k == 'S')).sum() / max(1, (k == 'S').sum()):.0%}"})
    print(pd.DataFrame(rows).to_string(index=False))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=["run", "score"])
    a = ap.parse_args()
    {"run": run, "score": score}[a.mode](a)
