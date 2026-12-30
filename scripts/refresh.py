"""Redoes whole platforms after a new delivery of files or a rule change (the date cutoff was removed on 24 Nov 2026), then
the dashboard. For one MEP's file, use scripts/add_data.py instead.

  cd "/Users/urtepuodziunaite/Desktop/November 2026/EU_TPD_dashboard"
  ~/miniconda3/envs/profile_analysis/bin/python scripts/refresh.py --new x=deliveries/X_members_translated_full_with_delta.zip --platforms all --check
  caffeinate -i ~/miniconda3/envs/profile_analysis/bin/python scripts/refresh.py --new x=deliveries/X_members_translated_full_with_delta.zip --platforms all

  --new PLATFORM=PATH  a zip or folder with that platform's files for all accounts (Facebook, Instagram, X: one file per
                       account). The old folder is moved to 1_social_media/_replaced/<time>/ and the new files take its place.
  --platforms LIST     the platforms to redo: all, or e.g. instagram,x (the ones given with --new are always included)
  --check              only the check: what changes, per platform; nothing is written
  --from-step STEP     carry on after a stop (the steps before it are kept as they are)
  --allow-fewer        go on although some MEPs have fewer comments in the new files than before
  --yes                don't ask before starting

Steps (each one's output in refresh_runs/<time>/<step>.log):
  replace    the new files in place of the old folder; new accounts added to the member list (as url_2 if url is taken)
  clean      step 1 for each platform (Facebook in 5 batches), with no date cutoff
  cap        step 3 for those platforms
  tag        step 2: only comments without a tag yet (no sample of capped MEPs: the tags are filters on kept comments)
  build      step 4 for each platform (Facebook in 5 batches)
  cluster    step 5 per platform: only the platforms whose comments changed are clustered and labelled again (the MEP's
             other platforms keep their themes and labels; the summary is redone); unchanged MEPs are skipped
  posts      the post files (X and TikTok posts come from the comment files; added accounts re-applied)
  dashboard  the dashboard rebuilt into hosting/site/, and MAIA's card files (member_cards.jsonl, platform_cards.jsonl); then it prints the deploy command
Takes hours (tagging and clustering most), free: ICA, with the key in ~/.config/ica/api_key.
"""
from __future__ import annotations

import argparse
import glob
import os
import shutil
import sys
import time
import unicodedata
import zipfile
from datetime import datetime
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import add_data as A  # noqa: E402  (shared: paths, the platforms' inputs, run(), next_version())

ROOT, SOCIAL, PY = A.ROOT, A.SOCIAL, A.PY
ALL = ["facebook", "instagram", "x", "linkedin", "tiktok", "youtube"]
STEPS = ["replace", "clean", "cap", "tag", "build", "cluster", "posts", "dashboard"]
RUNS = ROOT / "refresh_runs"
LOCK = SOCIAL / ".pipeline.lock"
READ = A.READ
# the date each step-1 loader uses for a comment (to count what the removed cutoff brings back)
DATES = {"facebook": ("FB_translated_comments/members_posts_translated/*.csv", "post_created_at_utc"),
         "instagram": ("IG_translated_comments/members_posts_translated_MEP/*_comments.csv", "timestamp"),
         "x": ("X_translated_comments/X_members_comments_translated/*.csv", "comment_created_at_utc"),
         "tiktok": ("TT_translated_comments/TT_MEP_full_comments_cleaned_translated.csv", "published_at"),
         "youtube": ("YT_translated_comments/youtube_comments_for_translation_part_*_translated*.csv", "comment_published_at"),
         "linkedin": ("LI_translated_comments/linkedin_comments_translated.csv", "comment_created_at_utc")}
OLD_PERIOD = ("2025-10-26", "2026-10-27")


def say(text=""):
    print(text, flush=True)


def stop(text):
    say(f"\nSTOPPED: {text}")
    sys.exit(1)


# ---------------------------------------------------------------------------------------------------------------------------
class Delivery:
    """The new files of one platform, from a zip or a folder."""

    def __init__(self, platform, path):
        self.platform, self.path = platform, Path(path).expanduser().resolve()
        if not self.path.exists():
            stop(f"--new {platform}: no such file or folder {self.path}")
        if self.path.suffix == ".zip":
            self.zip = zipfile.ZipFile(self.path)
            self.names = sorted(n for n in self.zip.namelist()
                                if n.lower().endswith(".csv") and "__MACOSX" not in n and not Path(n).name.startswith("."))
        else:
            self.zip = None
            self.names = sorted(str(p) for p in self.path.rglob("*.csv"))
        if not self.names:
            stop(f"--new {platform}: no CSV files in {self.path}")

    def base(self, name):
        return unicodedata.normalize("NFC", Path(name).name)

    def read(self, name, **kw):
        if self.zip:
            with self.zip.open(name) as fh:
                return pd.read_csv(fh, **READ, **kw)
        return pd.read_csv(name, **READ, **kw)

    def extract_to(self, folder):
        folder.mkdir(parents=True)
        for name in self.names:
            target = folder / self.base(name)
            if self.zip:
                with self.zip.open(name) as src, open(target, "wb") as dst:
                    shutil.copyfileobj(src, dst)
            else:
                shutil.copy2(name, target)


def member_of(platform, frame):
    key = A.MEMBER_KEY[platform]
    values = sorted(set(frame[key]) - {""}) if key in frame.columns else []
    return values


def check_delivery(dl, meps, allow_fewer):
    """Compares the new files with the current folder, per MEP. Returns (report lines, new accounts, problems)."""
    p = dl.platform
    spec = A.PLATFORMS[p]
    key = A.MEMBER_KEY[p]
    id_col = "comment_id" if p in ("instagram", "x") else None
    link_col = {"facebook": "group_source_url", "instagram": "post_username", "x": "source_url"}[p]
    by_name = {A.name_key(n): m for n, m in zip(meps["full_name"], meps["mep_id"])}
    known = set(meps["mep_id"])

    def mep_id_of(values):
        if p == "facebook":
            return by_name.get(A.name_key(values[0])) if values else None
        return values[0] if values and values[0] in known else None

    problems, new_stats, accounts = [], {}, {}
    for name in dl.names:
        head = dl.read(name, nrows=0).columns
        missing = [c for c in spec["columns"] if c not in head and c != key]
        if missing:
            problems.append(f"{dl.base(name)}: lacks columns step 1 needs: {missing}")
            continue
        if p == "instagram" and not dl.base(name).endswith("_comments.csv"):
            problems.append(f"{dl.base(name)}: Instagram files must end in _comments.csv (step 1 reads only those)")
        cols = [c for c in (key, id_col, link_col, "Delta", "delta") if c and c in head]
        f = dl.read(name, usecols=cols)
        values = member_of(p, f)
        m = mep_id_of(values)
        if len(values) > 1 or not m:
            problems.append(f"{dl.base(name)}: {'several MEPs ' + str(values[:3]) if len(values) > 1 else 'no MEP found (' + str(values[:1]) + ')'}")
            continue
        dcol = "Delta" if "Delta" in f.columns else ("delta" if "delta" in f.columns else None)
        st = new_stats.setdefault(m, {"rows": 0, "ids": set(), "delta": 0, "files": 0})
        st["rows"] += len(f); st["files"] += 1
        if id_col:
            st["ids"] |= set(f[id_col])
        if dcol:
            st["delta"] += int(f[dcol].astype(str).str.strip().str.lower().isin(["yes", "true", "1", "y"]).sum())
        links = sorted(set(f[link_col]) - {""})
        if links:
            accounts.setdefault(m, set()).add(links[0])

    old_stats = {}
    for f in sorted(glob.glob(str(spec["folder"] / spec["pattern"]))):
        if Path(f).name.startswith("unmatched_"):
            continue
        try:
            o = pd.read_csv(f, usecols=lambda c: c in (key, id_col), **READ)
        except Exception:   # noqa: BLE001
            continue
        values = member_of(p, o)
        m = mep_id_of(values) if values else None
        if not m:
            continue
        st = old_stats.setdefault(m, {"rows": 0, "ids": set()})
        st["rows"] += len(o)
        if id_col:
            st["ids"] |= set(o[id_col])

    added = gone = 0
    fewer = []
    for m, st in new_stats.items():
        old = old_stats.get(m, {"rows": 0, "ids": set()})
        if id_col:
            a, g = len(st["ids"] - old["ids"]), len(old["ids"] - st["ids"])
        else:
            a, g = st["delta"], max(0, old["rows"] - (st["rows"] - st["delta"]))
        added += a; gone += g
        if st["rows"] < old["rows"]:
            fewer.append((m, old["rows"], st["rows"]))
    missing_meps = sorted(set(old_stats) - set(new_stats))
    lines = [f"{p}: {len(dl.names)} new files for {len(new_stats)} MEPs (before: {len(old_stats)}) · comments "
             f"{sum(s['rows'] for s in old_stats.values()):,} → {sum(s['rows'] for s in new_stats.values()):,} · new {added:,}"
             f"{' (Delta: ' + format(sum(s['delta'] for s in new_stats.values()), ',') + ')' if any(s['delta'] for s in new_stats.values()) else ''}"
             f" · gone {gone:,} · new MEPs on {p}: {len(set(new_stats) - set(old_stats))}"]
    if fewer:
        lines.append(f"  MEPs with fewer comments than before: {len(fewer)}, e.g. {fewer[:3]}")
        if not allow_fewer:
            problems.append(f"{len(fewer)} MEPs would have fewer {p} comments (add --allow-fewer to go on)")
    if missing_meps:
        lines.append(f"  MEPs in the old folder but not in the new files: {len(missing_meps)}, e.g. {missing_meps[:5]} (their {p} comments would go)")
        if not allow_fewer:
            problems.append(f"{len(missing_meps)} MEPs would lose all their {p} comments (add --allow-fewer to go on)")
    # accounts the member list doesn't have yet
    cols = [c for c in meps.columns if c.startswith(p if p != "x" else "x_") and c.endswith(("url", "url_2"))]
    unknown = []
    for m, links in accounts.items():
        row = meps[meps["mep_id"] == m].iloc[0]
        have = {A.handle(row[c]) for c in cols if row[c]}
        unknown += [(m, link) for link in links if A.handle(link) not in have]
    if unknown:
        lines.append(f"  accounts not in the member list yet: {len(unknown)} (added as second accounts in 'replace'), e.g. "
                     f"{[u[1] for u in unknown[:4]]}")
    return lines, unknown, problems


def comeback_counts(platforms):
    """Comments outside the old period (26 Oct 2025 – 26 Oct 2026), which the removed cutoff now keeps."""
    out = {}
    for p in platforms:
        pattern, col = DATES[p]
        n = 0
        for f in glob.glob(str(SOCIAL / pattern)):
            if Path(f).name.startswith("unmatched_"):
                continue
            try:
                s = pd.read_csv(f, usecols=[col], **READ)[col].str[:10]
            except ValueError:
                continue
            n += int(((s != "") & ((s < OLD_PERIOD[0]) | (s >= OLD_PERIOD[1]))).sum())
        out[p] = n
    return out


# ---------------------------------------------------------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter,
                                 epilog=__doc__.split("\n", 2)[2])
    ap.add_argument("--new", action="append", default=[], metavar="PLATFORM=PATH")
    ap.add_argument("--platforms", default="")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--from-step", choices=STEPS, default="replace")
    ap.add_argument("--allow-fewer", action="store_true")
    ap.add_argument("--yes", action="store_true")
    a = ap.parse_args()

    deliveries = {}
    for item in a.new:
        p, _, path = item.partition("=")
        if p not in ("facebook", "instagram", "x") or not path:
            stop(f"--new {item!r}: use facebook=PATH, instagram=PATH or x=PATH (one file per account)")
        deliveries[p] = Delivery(p, path)
    platforms = ALL if a.platforms.strip() == "all" else [p for p in a.platforms.split(",") if p]
    unknown_p = set(platforms) - set(ALL)
    if unknown_p:
        stop(f"--platforms: unknown {sorted(unknown_p)}")
    platforms = [p for p in ALL if p in set(platforms) | set(deliveries)]
    if not platforms:
        stop("nothing to redo: give --new and/or --platforms")

    say(f"Platforms to redo: {', '.join(platforms)}")
    todo = STEPS[STEPS.index(a.from_step):]
    meps = A.mep_table()
    unknown_accounts, problems = {}, []
    if "replace" in todo:
        for p, dl in deliveries.items():
            lines, unknown, probs = check_delivery(dl, meps, a.allow_fewer)
            for line in lines:
                say(line)
            unknown_accounts[p], problems = unknown, problems + probs
    back = comeback_counts([p for p in platforms if p not in deliveries])
    if back:
        say("Comments the removed date cutoff brings back: " + ", ".join(f"{p} {n:,}" for p, n in back.items()))
    say(f"Steps: {' -> '.join(todo)} (hours: tagging and clustering take most; free, ICA)")
    if problems:
        stop("the delivery has problems, nothing was written:\n  " + "\n  ".join(problems[:20]))
    if a.check:
        say("\n--check: nothing was written.")
        return
    if LOCK.exists():
        stop(f"another run holds {LOCK} (pid {LOCK.read_text().strip()}); if none is running, delete the file")
    if (A.TAGS / "STOP").exists():
        stop(f"{A.TAGS / 'STOP'} exists: delete it if no tagging run is going")
    if not ((Path.home() / ".config" / "ica" / "api_key").is_file() or os.getenv("ICA_API_KEY")):
        stop("no ICA key: tagging and clustering read ~/.config/ica/api_key (or ICA_API_KEY)")
    if not a.yes and input("\nStart? [y/N] ").strip().lower() not in ("y", "yes"):
        say("Not started.")
        return

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    run_dir = RUNS / stamp
    run_dir.mkdir(parents=True, exist_ok=True)
    LOCK.write_text(str(os.getpid()))
    started = time.time()
    try:
        say(f"\nRun folder: {run_dir.relative_to(ROOT)}")
        if "replace" in todo:
            for p, dl in deliveries.items():
                folder = A.PLATFORMS[p]["folder"]
                moved = SOCIAL / "_replaced" / stamp / folder.relative_to(SOCIAL)
                moved.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(folder), moved)
                dl.extract_to(folder)
                say(f"replace   {p}: {len(dl.names)} files in {folder.relative_to(ROOT)} (the old ones in {moved.relative_to(ROOT)})")
                for m, link in unknown_accounts.get(p, []):
                    A.added_data.add_account(m, p, link if p != "instagram" else f"https://www.instagram.com/{link}/", dl.path.name)
            for line in A.added_data.apply_accounts():
                say(f"          member list: {line}")

        notebook = [PY, ROOT / "scripts" / "run_notebook.py", A.PREPROCESS_NB]
        if "clean" in todo:
            for p in platforms:
                for batch in (["1/5", "2/5", "3/5", "4/5", "5/5"] if p == "facebook" else [""]):
                    env = {"STAGE": "clean", "RUN_PLATFORMS": p, **({"FILE_BATCH": batch} if batch else {})}
                    minutes = A.run("clean", run_dir, notebook, env=env)
                    say(f"clean     {p}{' batch ' + batch if batch else ''} ({minutes:.0f} min)")
        if "cap" in todo:
            minutes = A.run("cap", run_dir, ["bash", ROOT / "scripts" / "normalize_v2.sh", *platforms])
            say(f"cap       {', '.join(platforms)} ({minutes:.0f} min)")
        if "tag" in todo:
            minutes = A.run("tag", run_dir, [PY, ROOT / "5_member_analysis" / "audit" / "tag_comments.py"],
                            env={"TAG_PLATFORMS": ",".join(platforms), "TAG_SKIP_SAMPLE": "1"})
            say(f"tag       new comments tagged ({minutes:.0f} min)")
        if "build" in todo:
            for p in platforms:
                for batch in (["1/5", "2/5", "3/5", "4/5", "5/5"] if p == "facebook" else [""]):
                    env = {"STAGE": "build", "RUN_PLATFORMS": p, **({"FILE_BATCH": batch} if batch else {})}
                    minutes = A.run("build", run_dir, notebook, env=env)
                    say(f"build     {p}{' batch ' + batch if batch else ''} ({minutes:.0f} min)")
        if "cluster" in todo:
            minutes = A.run("cluster", run_dir, [PY, A.CLUSTERING / "run_clustering.py", "--chunks", "14"])
            log = (run_dir / "cluster.log").read_text(encoding="utf-8", errors="replace")
            say(f"cluster   done ({minutes:.0f} min); {log.count('finished already (SKIP_DONE)')} chunks had nothing to do")
        if "posts" in todo:
            for script in ("make_comment_post_files.py", "make_post_files.py"):
                minutes = A.run("posts", run_dir, ["python3", SOCIAL / script])
            say(f"posts     post files rebuilt ({minutes:.0f} min)")
        if "dashboard" in todo:
            minutes = 0
            # the site, then MAIA's card files from it (member_cards.jsonl, platform_cards.jsonl): they read people.json
            for script in ("build_map.py", "export_for_chroma.py", "export_platform_cards.py", "export_commissioners.py"):
                minutes += A.run("dashboard", run_dir, ["python3", script], cwd=ROOT / "2_dashboard")
            say(f"dashboard rebuilt into {A.SITE.relative_to(ROOT)}/, MAIA's card files in 2_dashboard/output/chroma/ ({minutes:.0f} min)")
    finally:
        LOCK.unlink(missing_ok=True)

    note = A.unfinished_note(started)
    if note:
        say(note)
    say(f"\nDone in {(time.time() - started) / 3600:.1f} h. Logs: {run_dir.relative_to(ROOT)}/")
    say("Put it live:")
    say(f'  cd "{ROOT}"')
    say("  " + A.DEPLOY.format(version=A.next_version()))


if __name__ == "__main__":
    main()
