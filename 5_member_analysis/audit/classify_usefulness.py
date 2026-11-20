"""Usefulness classifier for comments: one model call per batch tags each comment 1 (useful) or 0 (not), with the SAME definition
as the hand-labelling sheet (comment_labels_200.xlsx). The tags are saved once, so the comment selection built on them is repeatable.

  pilot  (the ~1,000 comments the audit agent labelled; prints agreement):
    ../../6_chatbot/.venv/bin/python classify_usefulness.py pilot --provider ica
  full   (every comment the normaliser can select: in the period, not a nested reply; resumable, writes usefulness_tags/<platform>.csv):
    ../../6_chatbot/.venv/bin/python classify_usefulness.py full --provider openai
  agree  (your own labels from comment_labels_200.xlsx vs the classifier, once you have labelled):
    ../../6_chatbot/.venv/bin/python classify_usefulness.py agree

Keys: ICA_API_KEY (ICA) or OPENAI_API_KEY (OpenAI) from EU_TPD_dashboard/.env. Model: gpt-6-luna (cheap); tags record model + prompt version.
"""
import argparse
import asyncio
import csv
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path

from openai import AsyncOpenAI

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent                       # the EU_TPD_dashboard project folder
ENV = ROOT / ".env"                             # ICA_API_KEY or OPENAI_API_KEY (or set it in the shell)
ELIGIBLE = HERE / "eligible"
# ^ normalize_comments.py run with the v2 filters and --profile-cap 10000000 (no cap): the comments each platform can select
#   (in the period, not a nested reply); its audit_<platform>/ folders record the exact settings
AUDIT_SCRATCH = Path("/private/tmp/claude-501/-Users-urtepuodziunaite/d94fbb70-9b2c-465e-b075-d0a439f97300/scratchpad/comment_audit")
TAG_DIR = HERE / "usefulness_tags"
PROMPT_VERSION = "kinds-v2 (27 Oct 2026)"
MODEL = "gpt-6-luna"
KINDS = ("S", "P", "C", "O")   # specific / generic support / generic criticism / other; "useful" (kept individually) = S
BATCH = 40
TEXT = {"x": ("comment_text", "translated_text"), "instagram": ("comment_text", "translated_text"),
        "youtube": ("comment", "translated_text"), "facebook": ("text", "translated_comment")}
SYSTEM = """You sort social-media comments written under the posts of Japanese members of parliament into four kinds:
S = specific: names a topic, policy, party, event or issue, or makes a specific claim, request, question, criticism or evaluation
    (e.g. 増税反対 / "against the tax rise"; "why didn't you raise Japanese wages first?"; "great job on the rice prices";
    "if the Ministry of Finance releases the budget it's solved"; pointed sarcasm about something the politician did).
P = generic support: thanks, greetings, congratulations, cheering, praise or loyalty with nothing specific
    (頑張って, 応援してます, 必勝, "thank you for your hard work", "you're the best", "I support you").
C = generic criticism: insults, "resign", "liar", "tax thief", "go away" with nothing specific.
O = other: off-topic chat, looks/food/photo comments, ads/spam, fragments that can't be understood.

Each comment comes as "n. JA: <original> | EN: <translation>". Reply with JSON only: {"labels": ["S", "P", ...]} with exactly
one letter per comment, in order."""


def env(name):
    if os.environ.get(name):
        return os.environ[name]
    for line in ENV.read_text(encoding="utf-8").splitlines():
        if line.startswith(name + "="):
            return line.split("=", 1)[1].strip()
    return ""


def client(provider):
    if provider == "ica":
        return AsyncOpenAI(api_key=env("ICA_API_KEY"), base_url=env("ICA_BASE_URL") or "https://api.servicesessentials.ibm.com/v1/agents",
                           timeout=180, max_retries=0, default_headers={"User-Agent": "japan-diet-chatbot/1.0"})
    return AsyncOpenAI(api_key=env("OPENAI_API_KEY"), timeout=120, max_retries=2)


def clip(s, n=400):
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    return s[:n]


STATS = {"saved": 0, "failed": 0, "last_error": ""}


async def classify_batch(cl, sem, items, provider):
    """items: [(ja, en)] -> kinds (None where no readable reply came back after 6 tries; a rerun retries those).
    Refusals and timeouts (rate limits) wait longer each time: 5, 10, 20, 40, 60 s."""
    user = "\n".join(f"{i + 1}. JA: {clip(ja)} | EN: {clip(en)}" for i, (ja, en) in enumerate(items))
    async with sem:
        for attempt in range(6):
            try:
                kw = {} if provider == "ica" else {"reasoning_effort": "low"}
                r = await cl.chat.completions.create(model=MODEL, messages=[{"role": "system", "content": SYSTEM},
                                                                           {"role": "user", "content": user}], **kw)
                text = r.choices[0].message.content or ""
                m = re.search(r"\{.*\}", text, re.S)
                labels = json.loads(m.group(0))["labels"] if m else None
                if isinstance(labels, list) and len(labels) == len(items) and all(x in KINDS for x in labels):
                    return labels
                STATS["last_error"] = f"unreadable reply: {text[:80]!r}"
            except Exception as e:   # noqa: BLE001
                STATS["last_error"] = f"{type(e).__name__}: {str(e)[:120]}"
            await asyncio.sleep(min(60, 5 * 2 ** attempt))
    return [None] * len(items)


async def run_batches(rows, provider, parallel, on_done=None):
    cl, sem = client(provider), asyncio.Semaphore(parallel)
    batches = [rows[i:i + BATCH] for i in range(0, len(rows), BATCH)]

    async def one(b):
        out = await classify_batch(cl, sem, [(r["ja"], r["en"]) for r in b], provider)
        if on_done:
            on_done(b, out)
        return out
    results = await asyncio.gather(*(one(b) for b in batches))
    return [x for out in results for x in out]


def kappa(a, b):
    n = len(a)
    po = sum(x == y for x, y in zip(a, b)) / n
    pa, pb = sum(a) / n, sum(b) / n
    pe = pa * pb + (1 - pa) * (1 - pb)
    return (po - pe) / (1 - pe) if pe < 1 else 1.0


def report(name, truth, pred, by=None):
    pairs = [(t, p, g) for t, p, g in zip(truth, pred, by or ["all"] * len(truth)) if p is not None]
    groups = sorted({g for _, _, g in pairs})
    print(f"\n{name}: {len(pairs)} comments compared ({len(truth) - len(pairs)} unreadable replies)")
    print(f"  {'':10} {'agree':>6} {'kappa':>6} {'useful: found':>14} {'useful: correct':>16}")
    for g in groups + (["ALL"] if len(groups) > 1 else []):
        sub = [(t, p) for t, p, gg in pairs if g in ("ALL", gg)]
        t, p = [x for x, _ in sub], [y for _, y in sub]
        tp = sum(1 for x, y in sub if x and y)
        rec = tp / max(1, sum(t)); prec = tp / max(1, sum(p))
        print(f"  {g:10} {sum(x == y for x, y in sub) / len(sub):>6.0%} {kappa(t, p):>6.2f} {rec:>14.0%} {prec:>16.0%}")


def pilot(a):
    import pandas as pd
    sys.path.insert(0, str(AUDIT_SCRATCH))
    from labels import LABELS
    rows = []
    for (p, st, seed, lst, kind) in LABELS:
        df = pd.read_pickle(AUDIT_SCRATCH / f"{p}_m.pkl")
        s = df[df.status == st].sample(100, random_state=seed).reset_index(drop=True)
        listed = set(lst)
        for pos in range(len(s)):
            useful = (pos in listed) if kind == "S" else (pos not in listed)
            rows.append({"platform": p, "ja": s.text_ja.iloc[pos], "en": s.text_en.iloc[pos], "truth": int(useful)})
    print(f"pilot: {len(rows)} comments labelled by the audit agent; classifying with {MODEL} via {a.provider} ...", flush=True)
    t0 = time.time()
    pred = asyncio.run(run_batches(rows, a.provider, a.parallel))
    print(f"{len(rows)} comments in {time.time() - t0:.0f} s with {a.parallel} parallel calls of {BATCH} "
          f"({len(rows) / max(1e-9, time.time() - t0):.1f} comments/s)")
    out = HERE / a.out
    json.dump([{**r, "kind": k, "pred": None if k is None else int(k == "S")} for r, k in zip(rows, pred)],
              open(out, "w", encoding="utf-8"), ensure_ascii=False)
    report("classifier (S = useful) vs audit agent", [r["truth"] for r in rows],
           [None if k is None else int(k == "S") for k in pred], [r["platform"] for r in rows])
    import collections
    print("  kinds:", dict(collections.Counter(pred)))
    print(f"\nsaved: {out}")


def full(a):
    TAG_DIR.mkdir(exist_ok=True)
    csv.field_size_limit(10 ** 9)
    for p, (ja_col, en_col) in TEXT.items():
        src = ELIGIBLE / f"{p}.csv"
        dst = TAG_DIR / f"{p}.csv"
        done = {}
        if dst.exists():
            with open(dst, encoding="utf-8", newline="") as f:
                done = {r["key"]: r["kind"] for r in csv.DictReader(f) if r.get("kind") in KINDS}
        with open(src, encoding="utf-8-sig", newline="") as f:
            rows = []
            for r in csv.DictReader(f):
                key = hashlib.sha256(f"{r.get(ja_col, '')}\x1f{r.get(en_col, '')}".encode()).hexdigest()[:24]
                if key not in done:
                    rows.append({"key": key, "ja": r.get(ja_col, ""), "en": r.get(en_col, "")})
        uniq = list({r["key"]: r for r in rows}.values())
        print(f"{p}: {len(done):,} already tagged, {len(uniq):,} to tag", flush=True)
        if not uniq:
            continue
        new = not dst.exists()
        fh = open(dst, "a", encoding="utf-8", newline="")
        w = csv.DictWriter(fh, fieldnames=["key", "kind", "useful", "model", "prompt_version"])
        if new:
            w.writeheader()
        count = {"n": 0}

        t0 = time.time()

        def save(batch, out):
            for r, y in zip(batch, out):
                if y is not None:
                    w.writerow({"key": r["key"], "kind": y, "useful": int(y == "S"), "model": MODEL, "prompt_version": PROMPT_VERSION})
                    STATS["saved"] += 1
                else:
                    STATS["failed"] += 1
            fh.flush()
            count["n"] += len(batch)
            if count["n"] % (BATCH * 25) < BATCH:
                rate = STATS["saved"] / max(1, time.time() - t0)
                left = (len(uniq) - count["n"]) / max(rate, 0.01) / 3600
                print(f"  {time.strftime('%H:%M:%S')} {p}: {count['n']:,}/{len(uniq):,} | saved {STATS['saved']:,}, failed "
                      f"{STATS['failed']:,} | {rate:.1f}/s, ~{left:.1f} h left for {p}"
                      + (f" | last error: {STATS['last_error']}" if STATS["failed"] else ""), flush=True)
        asyncio.run(run_batches(uniq, a.provider, a.parallel, save))
        fh.close()
    print(f"done: saved {STATS['saved']:,}, failed {STATS['failed']:,}. Rerun the same command to retry the failed ones.")


def agree(a):
    from openpyxl import load_workbook
    key = {r["n"]: r for r in json.load(open(HERE / "answer_key_DO_NOT_OPEN_before_labelling.json", encoding="utf-8"))}
    ws = load_workbook(HERE / "comment_labels_200.xlsx").active
    mine = {}
    for row in ws.iter_rows(min_row=2, values_only=True):
        n, lab = row[0], str(row[4] or "").strip().lower()
        if lab in ("y", "n"):
            mine[n] = int(lab == "y")
    if not mine:
        sys.exit("no y/n labels in comment_labels_200.xlsx yet")
    print(f"{len(mine)} of your labels (y/n; '?' and blanks left out)")
    plat = [key[n]["platform"] for n in mine]
    agent = [1 if key[n]["agent"] == "S" else 0 for n in mine]
    report("audit agent vs YOU", list(mine.values()), agent, plat)
    pilot_file = HERE / (a.out if a.out != "pilot_classifier_vs_agent.json" else "pilot_classifier_vs_agent.json")
    if pilot_file.exists():
        # the sheet's comments are part of the pilot's 1,000: match them by platform + Japanese text
        texts = {row[0]: str(row[2] or "") for row in ws.iter_rows(min_row=2, values_only=True)}
        pilot_pred = {(r["platform"], clip(r["ja"])): r["pred"] for r in json.load(open(pilot_file, encoding="utf-8"))}
        clf = [pilot_pred.get((key[n]["platform"], clip(texts[n]))) for n in mine]
        report(f"classifier vs YOU ({pilot_file.name})", list(mine.values()), clf, plat)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("mode", choices=["pilot", "full", "agree"])
    ap.add_argument("--provider", choices=["ica", "openai"], default="ica")
    ap.add_argument("--parallel", type=int, default=12, help="calls at once (ICA refuses bursts: 12 is safe)")
    ap.add_argument("--batch", type=int, default=BATCH, help="comments per call (default 40)")
    ap.add_argument("--out", default="pilot_classifier_vs_agent.json", help="pilot: where to save the predictions")
    a = ap.parse_args()
    globals()["BATCH"] = a.batch
    {"pilot": pilot, "full": full, "agree": agree}[a.mode](a)


if __name__ == "__main__":
    main()
