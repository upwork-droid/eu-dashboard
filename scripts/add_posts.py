"""Adds a delivery of the MEPs' own posts (X now) and takes it through to the dashboard: every post counts, the topics of the MEPs
whose posts changed are updated, and the X card is redone. Run it whenever a new post delivery arrives (they may come regularly).

  cd "/Users/urtepuodziunaite/Desktop/November 2026/EU_TPD_dashboard"
  ~/miniconda3/envs/profile_analysis/bin/python scripts/add_posts.py x ~/Downloads/X_members_post_texts_translated.zip
  --replace          the delivery is the complete set: it replaces every post (default: merged in by post_id)
  --check            only show what it would change (nothing is written)
  --from-step topics carry on from a step after a failure (the steps before it are kept as they are)
  --recluster        make every MEP's topics from scratch (labels redone) instead of adding new posts to the topics they fit
  --yes              don't ask before starting
Steps (each one's output is in add_posts_runs/<time>_<platform>/<step>.log):
  merge      the delivery into 1_social_media/<platform>_posts_translated (1_social_media/own_posts.py): by post_id, new posts added,
             known posts updated (a delivery that lost a post's text keeps the old text), nothing deleted unless --replace
  posts      the dashboard's post file (1_social_media/make_comment_post_files.py): every post counts, with its reactions and comments
  topics     what they post about (5_member_analysis/post_topics/post_topics.py), only for the MEPs whose posts changed: new posts
             join the topics they fit, only new topics are labelled (claude-opus-5-5 on ICA, free; embeddings local)
  dashboard  the dashboard rebuilt into hosting/site/, and MAIA's card files (member_cards.jsonl, platform_cards.jsonl)
At the end it prints the deploy command and the MAIA load for the MEPs that changed.
"""
from __future__ import annotations

import argparse
import atexit
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "1_social_media"))
sys.path.insert(0, str(ROOT / "scripts"))
import own_posts  # noqa: E402
from add_data import DEPLOY, MEP_LIST, PY, READ, SITE, SOCIAL, next_version, run, say, stop  # noqa: E402

RUNS = ROOT / "add_posts_runs"
STEPS = ["merge", "posts", "topics", "dashboard"]
TOPICS = ROOT / "5_member_analysis" / "post_topics" / "post_topics.py"


def main():
    import pandas as pd
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter,
                                 epilog=__doc__.split("\n", 2)[2])
    ap.add_argument("platform", choices=sorted(own_posts.PLATFORMS))
    ap.add_argument("delivery", nargs="?", help="zip or folder (not needed with --from-step after merge)")
    ap.add_argument("--replace", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--from-step", choices=STEPS, default="merge")
    ap.add_argument("--recluster", action="store_true")
    ap.add_argument("--yes", action="store_true")
    a = ap.parse_args()
    todo = STEPS[STEPS.index(a.from_step):]
    changed = []
    if "merge" in todo:
        if not a.delivery:
            stop("give the delivery (zip or folder)")
        say(f"Reading {a.delivery} …")
        new, digest = own_posts.read_delivery(a.platform, a.delivery)
        merged, report = own_posts.merge(own_posts.load(a.platform), new, a.replace)
        known = set(pd.read_csv(MEP_LIST, **READ)["mep_id"])
        unknown = own_posts.check_meps(new, known)
        say(f"  {len(new):,} posts in the delivery, from {new['mep_id'].nunique()} MEPs ({new['user_name'].str.lower().nunique()} accounts)")
        say(f"  merged: {report['posts_before']:,} -> {report['posts_after']:,} posts | new {report['added']:,} | text changed "
            f"{report['text_changed']:,} | counts changed {report['counts_changed']:,}" + (" | REPLACES every earlier post" if a.replace else ""))
        say(f"  MEPs whose posts changed: {len(report['meps_changed'])} (topics redone for {len(report['meps_with_new_text'])})")
        if unknown:
            say(f"  NOT in the member list (their posts are kept, but no card can show them): {unknown[:10]}")
        no_text = int((new["text_en"].str.strip() == "").sum())
        say(f"  posts without words to read (only links, mentions, emoji, or no text collected): {no_text:,} (counted, no topic)")
        changed = report["meps_with_new_text"]
        if a.check:
            say("\n--check: nothing written.")
            return
    if not a.yes and input("\nStart? [y/N] ").strip().lower() not in ("y", "yes"):
        say("Not started.")
        return
    lock = SOCIAL / ".pipeline.lock"   # shared with add_data.py and refresh.py: one pipeline run at a time
    if lock.exists():
        stop(f"another run holds {lock} (pid {lock.read_text().strip()}); if none is running, delete the file")
    lock.write_text(str(os.getpid()))
    atexit.register(lambda: lock.unlink(missing_ok=True))
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    run_dir = RUNS / f"{stamp}_{a.platform}"
    run_dir.mkdir(parents=True, exist_ok=True)
    started = time.time()
    say(f"\nRun folder: {run_dir.relative_to(ROOT)}")
    if "merge" in todo:
        own_posts.write(a.platform, merged, report, a.delivery, digest)
        (run_dir / "changed_meps.json").write_text(json.dumps(changed), encoding="utf-8")
        say(f"merge     {own_posts.merged_path(a.platform).relative_to(ROOT)}: {report['posts_after']:,} posts")
    if "posts" in todo:
        minutes = run("posts", run_dir, ["python3", SOCIAL / "make_comment_post_files.py"])
        say(f"posts     the dashboard's post file rebuilt ({minutes:.1f} min)")
    if "topics" in todo:
        cmd = [PY, TOPICS, a.platform] + (["--recluster"] if a.recluster else [])
        if changed and not a.recluster:
            cmd += ["--meps", ",".join(changed)]   # (from --from-step topics: every MEP whose fingerprint changed)
        minutes = run("topics", run_dir, cmd)
        tail = (run_dir / "topics.log").read_text(encoding="utf-8", errors="replace").strip().splitlines()[-1:]
        say(f"topics    {tail[0] if tail else 'done'} ({minutes:.0f} min)")
    if "dashboard" in todo:
        minutes = 0
        for script in ("build_map.py", "export_for_chroma.py", "export_platform_cards.py"):
            minutes += run("dashboard", run_dir, ["python3", script], cwd=ROOT / "2_dashboard")
        say(f"dashboard rebuilt into {SITE.relative_to(ROOT)}/, MAIA's card files in 2_dashboard/output/chroma/ ({minutes:.1f} min)")
    say(f"\nDone in {(time.time() - started) / 60:.0f} min. Logs: {run_dir.relative_to(ROOT)}/")
    say("Put it live:")
    say(f'  cd "{ROOT}"')
    say("  " + DEPLOY.format(version=next_version()))
    if changed:
        say(f"MAIA (the {len(changed)} MEPs whose posts changed):")
        say(f"  cd ../maia/maia-ingest && DATABASE_URL=... ../.venv/bin/python -m maia_ingest --members {','.join(changed)} --embed none")


if __name__ == "__main__":
    main()
