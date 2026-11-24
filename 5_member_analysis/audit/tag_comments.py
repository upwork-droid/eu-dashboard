"""Step 2: tags every usable top-level comment with its kind (S specific / P generic support / C generic criticism / O other)
and its stance toward the MEP (+ / - / 0), with gpt-6-luna on ICA (free). Runs unattended and can be stopped and restarted.

  cd "/Users/urtepuodziunaite/Desktop/November 2026/EU_TPD_dashboard"
  nohup caffeinate -i ~/miniconda3/envs/profile_analysis/bin/python 5_member_analysis/audit/tag_comments.py \
      >> 5_member_analysis/audit/usefulness_tags/run.log 2>&1 &

  progress:  tail -f 5_member_analysis/audit/usefulness_tags/run.log
  stop:      touch 5_member_analysis/audit/usefulness_tags/STOP   (finishes the calls in flight, then exits)
  restart:   the same command (delete STOP first); comments already tagged are skipped, failed ones are retried

What (decided 18 Nov: cap first, then tag): phase 1 = for every MEP above its platform's cap, a random sample of up to
3,000 of its comments (the cap keeps the most liked, so the mood of these MEPs comes from the sample); phase 2 = every
comment the cap kept (1_social_media/normalized_comments, step 3), on all platforms. Run step 3 first.
Keys: every saved key (~/.config/ica/api_key, api_key_2, api_key_3, ...) that answers a test call at the start is used,
each with its own pace: it starts at START_WORKERS calls at once and adds STEP every WINDOW seconds while its comments per
second keep rising; if ICA refuses or errors, it halves; if more calls stop helping, it goes back to its best level and
tries again later. A key ICA refuses ("Unknown / Invalid icaKey", usually a pause after heavy use) waits KEY_PAUSE while the
other keys go on, and is dropped after KEY_GIVE_UP of refusals; the run stops only if every key is dropped. Every call is
logged in usefulness_tags/api_calls.jsonl, with the key file it used.
Data added later (scripts/add_data.py): TAG_PLATFORMS=facebook and TAG_MEMBERS=<member_id>,... tag only those members' comments
on those platforms (the sample is drawn as in a full run, then narrowed to them), so the other MEPs are left as they are.
Writes usefulness_tags/<platform>.csv: key, kind, stance, useful, model, prompt_version (key = comment_tags.comment_key, the
key scripts/normalize_comments.py looks up).
"""
import asyncio
import csv
import json
import os
import sys
import time
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from comment_tags import (MODEL, PROMPT_VERSION, ROOT, SYSTEM, clip, client_for, comment_key, error_text,  # noqa: E402
                          parse, saved_keys)

CLEANED = ROOT / "1_social_media" / "cleaned_comments"
NORMALIZED = ROOT / "1_social_media" / "normalized_comments"
AUDIT_DIRS = {"facebook": "FB", "instagram": "IG", "x": "X", "linkedin": "LI", "tiktok": "TT", "youtube": "YT"}
TAGS = HERE / "usefulness_tags"
TEXT = {"facebook": ("text", "translated_comment"), "instagram": ("text", "translated_comment"),
        "x": ("text", "translated_comment"), "linkedin": ("text", "translated_comment"),
        "tiktok": ("comment", "translated_text"),
        "youtube": ("comment", "translated_text")}
FIELDS = ["key", "kind", "stance", "useful", "model", "prompt_version"]

BATCH = 40                 # comments per call (100 lost count in the test)
REASONING = "low"          # the test: "none" was no faster on ICA and changed 1 in 7 kinds; "minimal" is refused
SAMPLE_PER_MEP = 3000      # phase 1: up to this many per capped MEP and platform
START_WORKERS, STEP, MIN_WORKERS, MAX_WORKERS = 20, 10, 5, 50   # per key; 90-100 on one key got it paused (18 Nov 13:20)
KEY_PAUSE, KEY_GIVE_UP = 15 * 60, 60 * 60   # ICA answers a paused key with "Unknown / Invalid icaKey": wait, then retry
WINDOW = 120               # seconds between speed decisions
MAX_TRANSIENT = 8          # refusals / timeouts / server errors per batch before it is set aside (a restart retries it)
SMOKE = os.getenv("TAG_SMOKE")   # a short test: 400 TikTok comments into usefulness_tags_smoke/, decisions every 20 s
if SMOKE:
    TAGS, WINDOW = HERE / "usefulness_tags_smoke", 20
PLATFORMS = [p for p in os.getenv("TAG_PLATFORMS", "").split(",") if p] or list(TEXT)   # data added later: only these
ONLY_MEMBERS = {m for m in os.getenv("TAG_MEMBERS", "").split(",") if m}                 # ... and only these MEPs
SKIP_SAMPLE = bool(os.getenv("TAG_SKIP_SAMPLE"))   # scripts/refresh.py: only the kept comments (phase 2), no sample of capped MEPs
if set(PLATFORMS) - set(TEXT):
    sys.exit(f"TAG_PLATFORMS must be among {list(TEXT)}")
LOG_CALLS = TAGS / "api_calls.jsonl"
FAILED = TAGS / "failed.jsonl"
STOP = TAGS / "STOP"
PID = TAGS / ".run.pid"


def now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def say(text):
    print(f"{now()} {text}", flush=True)


class Key:
    """One ICA key with its own pace and its own pauses."""
    def __init__(self, name, cl):
        self.name, self.client = name, cl
        self.limit = START_WORKERS
        self.pause_until = 0.0         # refused: no calls until then
        self.trouble_since = None
        self.dead = False
        self.window = {"comments": 0, "calls": 0, "refused": 0}
        self.baseline, self.hold = None, 0


class State:
    def __init__(self):
        self.keys = []
        self.stop = False
        self.fatal = ""
        self.paused = False            # loading the next platform: the controller skips that window
        self.tagged = 0                # this run
        self.failed = 0
        self.segment = ""
        self.segment_left = 0
        self.remaining_all = 0
        self.writers = {}
        self.done = {}


def platform_cap(platform):
    """The cap step 3 used for this platform (None = no cap), from its normalization_config.json."""
    path = ROOT / "1_social_media" / f"{AUDIT_DIRS[platform]}_translated_comments" / "normalization_audit" / "normalization_config.json"
    if not path.is_file():
        sys.exit(f"{platform}: step 3 has not run (no {path}); run bash scripts/normalize_v2.sh first")
    cap = int(json.loads(path.read_text(encoding="utf-8"))["profile_cap"])
    return None if cap >= 10 ** 9 else cap


def read_comments(path, platform, member_only=False):
    orig, en = TEXT[platform]
    columns = ["member_id", "is_top_level", "analysis_eligible"] + ([] if member_only else [orig, en])
    f = pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8-sig", usecols=columns)
    return f[(f["is_top_level"] == "True") & (f["analysis_eligible"] == "True")]


def only_members(f):
    return f[f["member_id"].isin(ONLY_MEMBERS)] if ONLY_MEMBERS else f


def light_counts():
    """Comments per platform in each phase (for the progress estimate)."""
    total = {}
    for p in (["tiktok"] if SMOKE else PLATFORMS):
        cap = platform_cap(p)
        per = only_members(read_comments(CLEANED / f"{p}_comments_cleaned.csv", p, member_only=True))["member_id"].value_counts()
        sample = int(per[per > cap].clip(upper=SAMPLE_PER_MEP).sum()) if cap else 0
        kept = len(only_members(read_comments(NORMALIZED / f"{p}_comments_normalized.csv", p, member_only=True)))
        total[p] = sample + kept
    return total, {}


def load(platform, phase, done):
    """The comments still to tag: phase 1 = the random sample of the MEPs above the cap, phase 2 = what the cap kept."""
    orig, en = TEXT[platform]
    if phase == 1:
        cap = platform_cap(platform)
        if not cap:
            return []
        f = read_comments(CLEANED / f"{platform}_comments_cleaned.csv", platform)
        counts = f["member_id"].value_counts()
        f = f.sample(frac=1, random_state=7)                       # the same draw as before the cap (seed 7, whole platform)
        f = f[f.groupby("member_id").cumcount() < SAMPLE_PER_MEP]
        f = f[f["member_id"].isin(counts[counts > cap].index)]     # only MEPs the cap trims
    else:
        f = read_comments(NORMALIZED / f"{platform}_comments_normalized.csv", platform)
    f = only_members(f)   # after the draw, so an added MEP's sample is the one a full run would take
    f = pd.DataFrame({"original": f[orig].to_numpy(), "english": f[en].to_numpy()})
    f["key"] = [comment_key(o, e) for o, e in zip(f["original"], f["english"])]
    f = f[~f["key"].isin(done)].drop_duplicates("key")
    return list(zip(f["key"], f["original"], f["english"]))


def open_writer(st, platform):
    path = TAGS / f"{platform}.csv"
    new = not path.exists()
    handle = open(path, "a", encoding="utf-8", newline="")
    writer = csv.DictWriter(handle, fieldnames=FIELDS)
    if new:
        writer.writeheader()
    st.writers[platform] = (handle, writer)


def log_call(entry):
    with open(LOG_CALLS, "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"time": now(), **entry}) + "\n")


async def handle(job, queue, st, k):
    platform, items, tries = job
    user = "\n".join(f"{i + 1}. ORIGINAL: {clip(o)} | EN: {clip(e)}" if clip(o) != clip(e) else f"{i + 1}. EN: {clip(e)}"
                     for i, (_, o, e) in enumerate(items))
    t0 = time.time()
    entry = {"key": k.name, "platform": platform, "comments": len(items), "try": tries + 1, "workers": k.limit}
    k.window["calls"] += 1
    try:
        r = await k.client.chat.completions.create(model=MODEL, reasoning_effort=REASONING,
                                                   messages=[{"role": "system", "content": SYSTEM},
                                                             {"role": "user", "content": user}])
        usage = r.usage
        entry.update(seconds=round(time.time() - t0, 2), input_tokens=getattr(usage, "prompt_tokens", None),
                     output_tokens=getattr(usage, "completion_tokens", None))
        labels = parse(r.choices[0].message.content, len(items))
        if labels:
            k.trouble_since = None
            handle_, writer = st.writers[platform]
            for (key, _, _), label in zip(items, labels):
                writer.writerow({"key": key, "kind": label[0], "stance": label[1], "useful": int(label[0] == "S"),
                                 "model": MODEL, "prompt_version": PROMPT_VERSION})
            handle_.flush()
            st.tagged += len(items)
            st.segment_left -= len(items)
            st.remaining_all -= len(items)
            k.window["comments"] += len(items)
            log_call({**entry, "status": "ok"})
            return
        entry.update(status="unreadable", reply=(r.choices[0].message.content or "")[:200])
    except Exception as e:   # noqa: BLE001
        code = getattr(e, "status_code", None)
        message = error_text(e)
        entry.update(seconds=round(time.time() - t0, 2), status=f"error {code or type(e).__name__}", error=message)
        if code == 404:   # the model is unknown: no point going on
            st.fatal, st.stop = message, True
            log_call(entry)
            return
        if code in (401, 403) or "icakey" in message.casefold():   # usually a pause after heavy use, not a dead key
            log_call(entry)
            queue.put_nowait((platform, items, tries))   # another key, or this one after its pause, takes it
            moment = time.time()
            k.trouble_since = k.trouble_since or moment
            if moment - k.trouble_since > KEY_GIVE_UP:
                if not k.dead:
                    k.dead = True
                    say(f"key {k.name}: refused for over {KEY_GIVE_UP // 60} min, no longer used ({message[:120]})")
                if all(key.dead for key in st.keys):
                    st.fatal, st.stop = f"every key refused for over {KEY_GIVE_UP // 60} min: {message}", True
            elif k.pause_until < moment:
                k.pause_until = moment + KEY_PAUSE
                k.limit = max(MIN_WORKERS, k.limit // 2)
                say(f"key {k.name}: ICA refused it ({message[:120]}); pausing it {KEY_PAUSE // 60} min, then {k.limit} "
                    "calls at once; the other keys go on")
            return
        if code is None or code == 429 or code >= 500:   # refusal, timeout, connection, server: wait and retry
            k.window["refused"] += 1
            log_call(entry)
            if tries + 1 < MAX_TRANSIENT:
                await asyncio.sleep(min(120, 5 * 2 ** tries))
                queue.put_nowait((platform, items, tries + 1))
            else:
                set_aside(st, platform, items, "kept failing (refused / timeouts)")
            return
    log_call(entry)
    # unreadable reply or a 400 for this content: split the batch so one comment can't sink the others
    if len(items) > 1:
        half = len(items) // 2
        queue.put_nowait((platform, items[:half], 0))
        queue.put_nowait((platform, items[half:], 0))
    elif tries + 1 < 3:
        queue.put_nowait((platform, items, tries + 1))
    else:
        set_aside(st, platform, items, entry.get("status", ""))


def set_aside(st, platform, items, why):
    st.failed += len(items)
    st.segment_left -= len(items)
    st.remaining_all -= len(items)
    with open(FAILED, "a", encoding="utf-8") as fh:
        for key, _, _ in items:
            fh.write(json.dumps({"time": now(), "platform": platform, "key": key, "why": why}) + "\n")


async def worker(k, i, queue, st):
    while not st.stop and not k.dead:
        if i >= k.limit or time.time() < k.pause_until:
            await asyncio.sleep(1)
            continue
        try:
            job = await asyncio.wait_for(queue.get(), timeout=1)
        except asyncio.TimeoutError:
            continue
        try:
            await handle(job, queue, st, k)
        finally:
            queue.task_done()


def decide(k, rate, w):
    """One key's ramp: more calls at once while it pays, half on refusals, back to its best level when it stops paying."""
    if time.time() < k.pause_until:
        return "paused"
    if w["refused"] > max(2, 0.02 * w["calls"]):
        k.limit, k.hold, k.baseline = max(MIN_WORKERS, k.limit // 2), 3, None
        return f"{w['refused']} refused: down to {k.limit}"
    if k.hold:
        k.hold -= 1
        return f"holding at {k.limit}"
    if k.baseline is None:
        k.baseline = (rate, k.limit)
        k.limit = min(MAX_WORKERS, k.limit + STEP)
        return f"trying {k.limit}"
    if rate > k.baseline[0] * 1.08 and k.limit < MAX_WORKERS:
        k.baseline = (rate, k.limit)
        k.limit = min(MAX_WORKERS, k.limit + STEP)
        return f"faster: trying {k.limit}"
    k.limit, k.hold = (k.baseline[1], 10) if rate <= k.baseline[0] * 1.08 else (k.limit, 10)
    k.baseline = None
    return f"no gain: staying at {k.limit}"


async def controller(st):
    while not st.stop:
        await asyncio.sleep(WINDOW)
        notes, total = [], 0.0
        for k in st.keys:
            w, k.window = k.window, {"comments": 0, "calls": 0, "refused": 0}
            rate = w["comments"] / WINDOW
            total += rate
            if k.dead:
                notes.append(f"{k.name}: dropped")
            elif not st.paused:
                notes.append(f"{k.name}: {rate:.0f}/s, {decide(k, rate, w)}")
        hours = st.remaining_all / total / 3600 if total else float("inf")
        say(f"speed {total:.0f} comments/s | {' | '.join(notes)} | {st.segment}: {max(st.segment_left, 0):,} left | "
            f"tagged this run {st.tagged:,}, set aside {st.failed:,} | all left ~{max(st.remaining_all, 0):,} "
            f"(~{hours:.1f} h at this speed)")


async def working_keys():
    """Every saved key that answers a one-comment test call."""
    keys = []
    for name, value in saved_keys():
        cl = client_for(value)
        try:
            await cl.chat.completions.create(model=MODEL, reasoning_effort=REASONING, messages=[
                {"role": "system", "content": SYSTEM}, {"role": "user", "content": "1. EN: Bravo!"}])
            keys.append(Key(name, cl))
            say(f"key {name}: works")
        except Exception as e:   # noqa: BLE001
            say(f"key {name}: not used ({error_text(e)[:150]})")
            await cl.close()
    return keys


async def run():
    TAGS.mkdir(exist_ok=True)
    if PID.exists():
        try:
            os.kill(int(PID.read_text()), 0)
            sys.exit(f"already running (pid {PID.read_text().strip()}); stop it with: touch {STOP}")
        except (ProcessLookupError, ValueError):
            pass
    PID.write_text(str(os.getpid()))
    st = State()
    say(f"start: {MODEL}, reasoning {REASONING}, {BATCH} per call, {START_WORKERS}->{MAX_WORKERS} calls at once per key, "
        f"prompt {PROMPT_VERSION}")
    st.keys = await working_keys()
    if not st.keys:
        PID.unlink(missing_ok=True)
        sys.exit("no ICA key answered: check them with check_ica_keys.py")
    for p in PLATFORMS:
        path = TAGS / f"{p}.csv"
        st.done[p] = set(pd.read_csv(path, dtype=str, usecols=["key"])["key"]) if path.exists() else set()
        open_writer(st, p)
    total, _ = light_counts()
    already = sum(len(v) for v in st.done.values())
    st.remaining_all = sum(total.values()) - already
    say(f"to tag: the capped MEPs' samples + the kept comments, {sum(total.values()):,} in all; already tagged {already:,} "
        f"(some of those are outside this set)")
    queue = asyncio.Queue()
    workers = [asyncio.create_task(worker(k, i, queue, st)) for k in st.keys for i in range(MAX_WORKERS)]
    ctl = asyncio.create_task(controller(st))
    try:
        for phase in ((1,) if SMOKE else (2,) if SKIP_SAMPLE else (1, 2)):
            for p in (["tiktok"] if SMOKE else PLATFORMS):
                if st.stop:
                    break
                st.paused = True
                items = await asyncio.to_thread(load, p, phase, st.done[p])
                items = items[:400] if SMOKE else items
                st.paused = False
                st.segment = f"{'sample of capped MEPs' if phase == 1 else 'kept'} {p}"
                st.segment_left = len(items)
                say(f"{st.segment}: {len(items):,} comments to tag")
                for i in range(0, len(items), BATCH):
                    queue.put_nowait((p, items[i:i + BATCH], 0))
                st.done[p].update(k for k, _, _ in items)   # phase 2 skips what phase 1 queued
                del items
                while not st.stop and queue._unfinished_tasks:   # noqa: SLF001
                    if STOP.exists():
                        say("STOP file found: finishing the calls in flight")
                        st.stop = True
                    await asyncio.sleep(2)
        if not st.stop:
            say("all comments tagged")
    finally:
        st.stop = True
        await asyncio.sleep(1)
        for t in workers + [ctl]:
            t.cancel()
        await asyncio.gather(*workers, ctl, return_exceptions=True)
        for k in st.keys:
            await k.client.close()
        for handle_, _ in st.writers.values():
            handle_.close()
        PID.unlink(missing_ok=True)
        say(f"end: tagged this run {st.tagged:,}, set aside {st.failed:,} (a restart retries them)"
            + (f" | STOPPED: ICA refused: {st.fatal}" if st.fatal else ""))
    if st.fatal:
        sys.exit(2)


if __name__ == "__main__":
    asyncio.run(run())
