#!/usr/bin/env python3
"""Weekly mode as one resumable command. Code owns the order of the steps; Claude and the user make the decisions.

Each call works out where the run is from the files in the run folder, does the next steps, and stops with exit
code 3 at a decision:
  1. capture (searches) and Sayurbox pack options; stops if a site is blocked, unverified, or needs a repair
  2. writes candidates.md                         -> stop: "selection needed" (Claude writes selections.csv)
  3. validates selections.csv                     -> stop on errors
  4. reads the product pages, writes confirm.md   -> stop: "confirmation needed" (show confirm.md to the user)
  5. with --confirmed (only after the user said yes): writes the pins, computes the index, builds the report
                                                  -> exit 0: add the lead
Editing selections.csv and running again reads the changed picks (readings from earlier in the run are reused
for an hour; --fresh reads every page) and rebuilds confirm.md.

Usage: python3 scripts/pipeline/weekly_run.py [--run <run_dir>] [--keywords telur ...] [--sites ...]
                                              [--extra "Segari=dada ayam boneless@ayam" ...] [--recapture]
                                              [--accept-location Astro] [--confirmed] [--fresh]
Exit code: 0 done, 3 stopped for a decision, anything else: a stage crashed.
"""
import argparse
import json
import subprocess
import sys
from datetime import date
from pathlib import Path

PIPELINE = Path(__file__).resolve().parent
sys.path.insert(0, str(PIPELINE.parent))
sys.path.insert(0, str(PIPELINE.parent / "tools"))
from lib.config import own_company, sites
from lib.location import mark_accepted
from lib.runlog import log_stage
from lib.schema import RUNS_DIR, TRACKED_SKUS, read_csv, run_file, save
from new_run import next_run_id
from pipeline.weekly_select import chip_candidates, candidates_md, confirm_md, kvi_specs, load, validate

STOPPED = 3


def run(script, *args, capture=False):
    proc = subprocess.run([sys.executable, str(PIPELINE / script), *map(str, args)], text=True,
                          stdout=subprocess.PIPE if capture else None, stderr=subprocess.STDOUT if capture else None)
    if capture:
        print(proc.stdout, end="")
    return proc.returncode, proc.stdout or ""


def stop(why, *details):
    print(f"\nSTOPPED: {why}")
    for d in details:
        print(f"  - {d}")
    sys.exit(STOPPED)


def open_stage(run_dir, name):
    """Log a stage start once (a stop and a re-run must not open it twice)."""
    path = run_file(run_dir, "run_log.json")
    events = [e for e in json.loads(path.read_text()) if e["stage"] == name] if path.exists() else []
    if not events or events[-1]["event"] == "end":
        log_stage(run_dir, name, "-", "-", "start")


def close_stage(run_dir, name):
    path = run_file(run_dir, "run_log.json")
    events = [e for e in json.loads(path.read_text()) if e["stage"] == name] if path.exists() else []
    if events and events[-1]["event"] == "start":
        log_stage(run_dir, name, "-", "-", "end")


def newer(a, b):
    """True if file a exists and is newer than file b (or b does not exist)."""
    return a.exists() and (not b.exists() or a.stat().st_mtime > b.stat().st_mtime)


def pages_to_read(urls, cached):
    """The Sayurbox pages whose pack options are not read yet in this run, in order."""
    return [u for u in urls if u not in cached]


def capture_gate(status, accepted):
    """Stop if any site needs a person or a repair before its results can be used."""
    people, repairs, retry = [], [], []
    for site, info in status.items():
        for f in info.get("failures", []):
            what = f"{site} {f.get('keyword', '')}: {f['detail']}"
            if f["type"] == "blocked" or (f["type"] == "unverified" and site not in accepted):
                people.append(what)
            elif f["type"] in ("layout", "build"):
                repairs.append(what)
            elif f["type"] == "failed":
                retry.append(what)
    if people:
        stop("ask the user (blocked, unverified or changed delivery location; show them the old and new text). If they "
             "confirm the address, re-run with --accept-location <Company>.", *people)
    if repairs:
        stop("a site's search changed: repair it (REPAIR-SEARCH, workflows/daily.md 'Repairing a site'), then re-run "
             "with --recapture --sites <Company> --keywords <failed keywords>.", *repairs)
    if retry:
        stop("searches failed to load (network or browser). Re-run with --recapture for those keywords.", *retry)


def update_dashboard(run_dir):
    """Add the run to history.db and rebuild dashboard.html. A failure here never fails the run."""
    tool = PIPELINE.parent / "tools" / "build_dashboard.py"
    proc = subprocess.run([sys.executable, str(tool), "--load", str(run_dir)], text=True, capture_output=True)
    print(proc.stdout.strip() if proc.returncode == 0 else f"WARNING: dashboard not updated ({proc.stderr.strip()[-200:]})")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", default=None, help="an existing run folder (default: create the next one for today)")
    ap.add_argument("--sites", nargs="*", default=sites())
    ap.add_argument("--keywords", nargs="*", default=None)
    ap.add_argument("--extra", nargs="*", default=[], metavar="SITE=QUERY@KEYWORD")
    ap.add_argument("--recapture", action="store_true", help="run the searches again (for --sites/--keywords)")
    ap.add_argument("--accept-location", nargs="*", default=[], metavar="COMPANY",
                    help="the user confirmed these sites' address although it was not verified or changed")
    ap.add_argument("--confirmed", action="store_true", help="the user confirmed confirm.md: write the pins")
    ap.add_argument("--fresh", action="store_true", help="read every product page again, reusing no earlier reading")
    ap.add_argument("--tracked", default=str(TRACKED_SKUS), help="the pins file (default: knowledge/config/tracked_skus.csv)")
    args = ap.parse_args()
    tracked = read_csv(args.tracked)

    if args.run:
        run_dir = Path(args.run)
    else:
        RUNS_DIR.mkdir(parents=True, exist_ok=True)
        run_dir = RUNS_DIR / next_run_id(RUNS_DIR, date.today().isoformat())
    run_dir.mkdir(parents=True, exist_ok=True)
    print(f"RUN_ID={run_dir.name}\nRUN_DIR={run_dir}")
    files = {n: run_file(run_dir, n) for n in ("raw_tiles.json", "chips.json", "candidates.md", "selections.csv",
                                      "proposed_pins.csv", "confirm.md")}

    # 1. capture
    if not files["raw_tiles.json"].exists() or args.recapture or args.extra:
        scope = ["--sites", *args.sites] + (["--keywords", *args.keywords] if args.keywords else [])
        if args.extra and not args.recapture and files["raw_tiles.json"].exists():
            extra_sites = sorted({e.partition("=")[0] for e in args.extra})
            extra_keywords = sorted({e.rpartition("@")[2] for e in args.extra})
            scope = ["--sites", *extra_sites, "--keywords", *extra_keywords]
        code, _ = run("weekly_capture.py", "capture", run_dir, *scope, *(["--extra", *args.extra] if args.extra else []))
        if code:
            sys.exit(code)
    raw, status, _ = load(run_dir)
    capture_gate(status, set(args.accept_location))
    mark_accepted(run_dir, [s for s in args.accept_location if s in status])   # later runs compare with it
    cached = json.loads(files["chips.json"].read_text()) if files["chips.json"].exists() else {}
    missing = pages_to_read(chip_candidates(raw, tracked), cached)
    if missing:                                      # only pages not read yet in this run (an extra search adds a few)
        fresh = run_file(run_dir, "chips_new.json")
        run("weekly_capture.py", "chips", *missing, "--json", fresh, capture=True)
        if fresh.exists():
            cached.update(json.loads(fresh.read_text()))
            fresh.unlink()
        save(files["chips.json"], json.dumps(cached, ensure_ascii=False, indent=1), encoding="utf-8")

    # 2. candidates, and the selection (judgment)
    save(files["candidates.md"], candidates_md(run_dir, tracked=tracked), encoding="utf-8")
    if not files["selections.csv"].exists():
        open_stage(run_dir, "select")
        stop(f"selection needed. Read {files['candidates.md']}, choose under knowledge/rules/selection_rules.md, "
             f"write {files['selections.csv']}, then run this command again with --run {run_dir}.")

    # 3. validate
    errors, warnings = validate(read_csv(files["selections.csv"]), kvi_specs(), raw)
    if errors:
        stop("selections.csv has errors; fix them and run again.", *errors)
    close_stage(run_dir, "select")

    # 4. read the pages and build the confirmation
    if newer(files["selections.csv"], files["proposed_pins.csv"]) or args.fresh:
        code, _ = run("weekly_capture.py", "read", run_dir, "--selections", files["selections.csv"],
                      *(["--fresh"] if args.fresh else []))
        if code:
            sys.exit(code)
        files["confirm.md"].unlink(missing_ok=True)
    if not files["confirm.md"].exists():
        save(files["confirm.md"], confirm_md(run_dir, tracked=tracked, warnings=warnings), encoding="utf-8")
    if not args.confirmed:
        open_stage(run_dir, "confirm")
        stop(f"confirmation needed. Show {files['confirm.md']} to the user. Only after they confirm, run again with "
             f"--run {run_dir} --confirmed. To change a pick, edit selections.csv and run again without --confirmed.")
    if newer(files["proposed_pins.csv"], files["confirm.md"]):
        stop("the proposed pins changed after confirm.md was written; run again without --confirmed and show the new one.")
    close_stage(run_dir, "confirm")

    # 5. write the pins, compute, report
    code, _ = run("weekly_capture.py", "write-pins", run_dir, "--tracked", args.tracked)
    if code:
        sys.exit(code)
    log_stage(run_dir, "compute", "-", "-", "start")
    code, out = run("compute_index.py", run_file(run_dir, "extracted_prices.csv"), "--our-company", own_company(),
                    "--out", run_file(run_dir, "comparison.csv"), capture=True)
    log_stage(run_dir, "compute", "-", "-", "end")
    if code:
        sys.exit(code)
    warnings = [l[3:] for l in out.partition("\nWARNINGS\n")[2].splitlines() if l.startswith(" - ")]
    blocking = [w for w in warnings if "no selected" not in w]
    if blocking:
        stop("compute_index warnings; resolve them, then run compute and the report by hand (SKILL.md).", *blocking)
    log_stage(run_dir, "report", "-", "-", "start")
    code, _ = run("build_report.py", run_dir)
    log_stage(run_dir, "report", "-", "-", "end")
    if code:
        sys.exit(code)
    update_dashboard(run_dir)
    print(f"\nDone: {run_dir / 'report.md'}. Add the lead (SKILL.md, End every run, step 3).")
    for w in warnings:
        print(f"  note: {w}")


if __name__ == "__main__":
    main()
