"""Step 5 for every MEP: runs YouTube_Comment_Clustering.ipynb chunk by chunk, without Jupyter.

  cd "/Users/urtepuodziunaite/Desktop/November 2026/EU_TPD_dashboard"
  nohup caffeinate -i ~/miniconda3/envs/profile_analysis/bin/python 5_member_analysis/clustering/run_clustering.py \
      --chunks 14 >> 5_member_analysis/clustering/run.log 2>&1 &

Each chunk runs every code cell in a fresh namespace with MEMBER_CHUNK = k/n, so memory holds one chunk's MEPs. MEPs that
finished earlier with the same input files and settings are skipped (the notebook's SKIP_DONE), so a stopped run carries on
where it left off, and after adding a missing profile the same command reruns only the MEPs whose files changed.
  --no-llm     clusters only (RUN_LLM = False): check the clusters before labelling
  --only k     run chunk k only        --from k     start at chunk k
  --cards-only redraw every member's card from the finished member files: no clustering, no AI (after a change to the card's
               layout); --members id1,id2 limits it to those members
  --members id1,id2   (without --cards-only) the full run for those members only, in one chunk; the others are kept as they are
               (scripts/add_data.py uses it). Ends with exit code 1 if a chunk failed.
Members left without a summary or a label (an AI call failed) are tried once more at the end; any still unfinished are written to
unfinished.json (scripts/refresh.py and add_data.py show them) with the command to run them again.
A refused ICA key or budget stops the whole run.
"""
import argparse
import json
import os
import sys
import time
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
NOTEBOOK = HERE / "YouTube_Comment_Clustering.ipynb"
UNFINISHED = HERE / "unfinished.json"   # MEPs still without a summary or a label after the retry (refresh.py / add_data.py show it)


def say(text):
    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {text}", flush=True)


def code_cells():
    cells = json.loads(NOTEBOOK.read_text(encoding="utf-8"))["cells"]
    return [(i, "".join(c["source"])) for i, c in enumerate(cells)
            if c["cell_type"] == "code" and not "".join(c["source"]).lstrip().startswith("%")]


def run_chunk(cells, chunk, ran=None):
    """Runs the notebook for one chunk; -> the fatal stop ("" if none). `ran` (a set) gets the member ids the chunk worked on."""
    os.environ["MEMBER_CHUNK"] = chunk
    namespace = {"__name__": "__main__"}
    try:
        for i, source in cells:
            try:
                exec(compile(source, f"<cell {i}>", "exec"), namespace)
            except Exception as error:   # noqa: BLE001
                if type(error).__name__ == "NothingToDo":
                    say(f"chunk {chunk}: {error}")
                    return ""
                raise
            if namespace.get("FATAL_STOP"):
                return namespace["FATAL_STOP"]
        return ""
    finally:
        if ran is not None:
            ran.update(namespace.get("results") or {})


def unfinished(member_ids):
    """The members whose saved result has no summary, or a theme without a label (an AI call that failed: ICA's empty replies, 24 Nov
    2026, left 4 MEPs without a summary and nothing said so)."""
    out = []
    for m in sorted(member_ids):
        path = HERE / "members" / f"{m}.json"
        d = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
        if not d.get("summary") or not all((c.get("label") or "").strip() for p in (d.get("platforms") or {}).values()
                                           for c in p.get("clusters") or []):
            out.append(m)
    return out


def cards_only(members=None):
    """Redraws the cards from the finished member files (members/<id>.json): the settings, the member list and the card cell only.
    No clustering, no AI. Each member's comment dates (the card's period) are read from their files when the card asks for them."""
    source = [s for _, s in code_cells()]
    settings = next(s for s in source if "CARD_THEMES =" in s)
    selection = next(s for s in source if "def member_files" in s)
    card = next(s for s in source if "def member_card(" in s)
    ns = {"__name__": "__main__"}
    exec(compile(settings, "<settings>", "exec"), ns)
    ns["SKIP_DONE"] = False   # every member, finished ones included
    exec(compile(selection, "<members>", "exec"), ns)
    pd = ns["pd"]
    ids = [m for m in ns["selected"]["member_id"] if not members or m in members]
    files = {m: ns["OUTPUT_MEMBERS_DIR"] / f"{m}.json" for m in ids}
    ns["results"] = {m: json.loads(p.read_text(encoding="utf-8")) for m, p in files.items() if p.is_file()}

    class CommentDates(dict):   # what comment_dates() reads, loaded per member on first use and not kept
        def __missing__(self, member_id):
            frame = pd.concat([pd.read_csv(p, encoding="utf-8-sig", dtype=str, keep_default_na=False,
                                           usecols=lambda c: c in ("platform", "comment_created_at_utc", "post_created_at_utc"))
                               for p in ns["member_files"](member_id).values()], ignore_index=True)
            return frame.loc[frame["platform"].isin(ns["PLATFORMS"])].reset_index(drop=True)
    ns["comments_by_member"] = CommentDates()
    ns["video_titles"] = pd.DataFrame(columns=["member_id", "post_id", "comments", "video_title"])   # EU: no video titles
    say(f"cards only: {len(ns['results'])} members")
    exec(compile(card, "<cards>", "exec"), ns)
    say("cards only: done")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--chunks", type=int, default=14)
    ap.add_argument("--from", dest="start", type=int, default=1)
    ap.add_argument("--only", type=int)
    ap.add_argument("--no-llm", action="store_true")
    ap.add_argument("--cards-only", action="store_true")
    ap.add_argument("--members", help="comma-separated member ids: their cards only (--cards-only) or their full run")
    a = ap.parse_args()
    os.environ["RUN_LLM"] = "0" if a.no_llm else "1"
    if a.cards_only:
        cards_only(set(a.members.split(",")) if a.members else None)
        return
    cells = code_cells()
    if a.members:   # the full run for these members only: the notebook's SELECT_MEMBERS, all of them in one chunk
        os.environ["SELECT_MEMBERS"] = a.members
        a.chunks, a.only = 1, 1
    chunks = [a.only] if a.only else range(a.start, a.chunks + 1)
    failed, ran = [], set()
    say(f"start: chunks {list(chunks)} of {a.chunks}, LLM {'off' if a.no_llm else 'on'}")
    for k in chunks:
        chunk = f"{k}/{a.chunks}"
        t0 = time.time()
        say(f"chunk {chunk}: start")
        try:
            fatal = run_chunk(cells, chunk, ran)
        except Exception:   # noqa: BLE001
            traceback.print_exc()
            failed.append(chunk)
            say(f"chunk {chunk}: FAILED (see the error above); going on with the next chunk")
            continue
        say(f"chunk {chunk}: done in {(time.time() - t0) / 60:.0f} min")
        if fatal:
            say(f"STOPPED: ICA refused ({fatal}). Fix the key, then run the same command again.")
            sys.exit(2)
    if not a.no_llm and ran:
        missing = unfinished(ran)
        if missing:   # once more for these only: what they have is reused (SKIP_DONE, label hash), only what is missing is asked for
            say(f"{len(missing)} members without a summary or a label (an AI call failed): trying them once more: {missing}")
            os.environ["SELECT_MEMBERS"] = ",".join(missing)
            fatal = run_chunk(cells, "1/1")
            if fatal:
                say(f"STOPPED: ICA refused ({fatal}). Fix the key, then run the same command again.")
                sys.exit(2)
            missing = unfinished(missing)
        if missing:
            UNFINISHED.write_text(json.dumps({"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "members": missing}, indent=1), encoding="utf-8")
            say(f"STILL UNFINISHED after the retry ({len(missing)}): {missing}. Their cards lack a summary or a label. Run again: "
                f"5_member_analysis/clustering/run_clustering.py --members {','.join(missing)}")
        else:
            UNFINISHED.unlink(missing_ok=True)
    say("end" + (f": failed chunks {failed} (run again: finished MEPs are skipped)" if failed else ": all chunks done"))
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
