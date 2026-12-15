#!/usr/bin/env python3
"""Daily mode in one command: new run folder, collect, QA, compute index, build report. No model involved.

It stops before the next stage, with exit code 3, whenever a decision belongs to a person or the model:
the QA result is not "pass", a pair needs the fallback flow, or compute_index printed warnings. Fix that
as workflows/daily.md Step 2 says, then run the remaining stages by hand (the run folder is printed).
A site whose delivery location cannot be read, or changed since the last accepted reading, stops the run (QA
"unverified"). If the user confirms the address is right, re-run with --accept-location <Company>. Warnings that do not block are printed at the end,
including compute_index's "no selected <company> item" (a keyword with no pin for us; listed under Flags).

Exit code: 0 report built, 3 stopped for review, any other non-zero: a stage crashed.

Usage: python3 scripts/pipeline/daily_run.py [--run <run_dir>] [--sites Segari Sayurbox Astro]
                                             [--keywords telur "cabe merah"] [--delay 0.6]
                                             [--accept-location Astro]
"""
import argparse
import json
import subprocess
import sys
from datetime import date
from pathlib import Path

PIPELINE = Path(__file__).resolve().parent
sys.path.insert(0, str(PIPELINE.parent))
from lib.config import own_company, sites
from lib.runlog import stage
from lib.schema import RUNS_DIR, run_file
sys.path.insert(0, str(PIPELINE.parent / "tools"))
from new_run import next_run_id

STOPPED = 3
NON_BLOCKING_COMPUTE = "no selected"            # compute_index: a keyword with no item pinned for our company


def run(script, *args, capture=False):
    """Run a pipeline script; stream its output unless captured. Returns (exit code, captured output)."""
    proc = subprocess.run([sys.executable, str(PIPELINE / script), *map(str, args)],
                          text=True, stdout=subprocess.PIPE if capture else None, stderr=subprocess.STDOUT if capture else None)
    if capture:
        print(proc.stdout, end="")
    return proc.returncode, proc.stdout or ""


def stop(run_dir, why):
    print(f"\nSTOPPED for review: {why}\nRun folder: {run_dir}\nSee workflows/daily.md Step 2, then run the remaining stages by hand.")
    sys.exit(STOPPED)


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
    ap.add_argument("--delay", type=float, default=0.6)
    ap.add_argument("--accept-location", nargs="*", default=[], metavar="COMPANY",
                    help="the user confirmed these sites' address although it was not verified or changed")
    args = ap.parse_args()

    if args.run:
        run_dir = Path(args.run)
    else:
        RUNS_DIR.mkdir(parents=True, exist_ok=True)
        run_dir = RUNS_DIR / next_run_id(RUNS_DIR, date.today().isoformat())
    run_dir.mkdir(parents=True, exist_ok=True)
    print(f"RUN_ID={run_dir.name}\nRUN_DIR={run_dir}")
    scope = ["--sites", *args.sites] + (["--keywords", *args.keywords] if args.keywords else [])

    code, _ = run("collect_pinned.py", run_dir, *scope, "--delay", args.delay)
    if code:
        sys.exit(code)                                   # the collector itself crashed or could not reach Chrome
    accept = ["--accept-location", *args.accept_location] if args.accept_location else []
    code, _ = run("qa_checks.py", run_dir, *scope, *accept)
    if code not in (0, 1, 2):
        sys.exit(code)
    qa = json.loads((run_file(run_dir, "qa_report.json")).read_text(encoding="utf-8"))
    if qa["status"] != "pass":
        stop(run_dir, f"QA status is '{qa['status']}'")
    if qa["fallback_pairs"]:
        stop(run_dir, f"{len(qa['fallback_pairs'])} pair(s) need the fallback flow: "
                      + ", ".join(f"{p.get('company')}/{p.get('keyword')}" for p in qa["fallback_pairs"]))

    with stage(run_dir, "compute"):
        code, out = run("compute_index.py", run_file(run_dir, "extracted_prices.csv"), "--our-company", own_company(),
                        "--out", run_file(run_dir, "comparison.csv"), capture=True)
    if code:
        sys.exit(code)
    warnings = [l[3:] for l in out.partition("\nWARNINGS\n")[2].splitlines() if l.startswith(" - ")]
    blocking = [w for w in warnings if NON_BLOCKING_COMPUTE not in w]
    if blocking:
        stop(run_dir, "compute_index warnings: " + "; ".join(blocking))

    with stage(run_dir, "report"):
        code, _ = run("build_report.py", run_dir)
    if code:
        sys.exit(code)
    update_dashboard(run_dir)
    print(f"\nDone: {run_dir / 'report.md'}")
    for w in qa["warnings"] + warnings:
        print(f"  note: {w}")


if __name__ == "__main__":
    main()
