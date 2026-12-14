#!/usr/bin/env python3
"""Repair cost log and budget: every site-extractor agent call is recorded, and capped per site.

Repairs are expensive (the most capable model, live pages, a collector and QA run per attempt), so each one
is logged in projects/check-price-index/repair_log.csv (kept in git, unlike the run folders) and a site
gets at most MAX_PER_WINDOW repairs in WINDOW_DAYS. A site that breaks more often has a different problem,
and the cap keeps the spend bounded.

  log_repair.py check <Company>                  before calling the agent. Exit 0 = allowed,
                                                 4 = budget used up: tell the user instead of repairing
  log_repair.py start <run> <Company>            just before calling the agent (logs the repair stage start)
  log_repair.py finish <run> <Company> --mode repair-extract|repair-search|build --failure "<qa reason>"
                       --attempts N --outcome accepted|rolled_back|not_a_layout_change|stopped
                       [--tokens N] [--notes "..."]
                                                 after the agent returns and the acceptance check ran;
                                                 minutes come from the run log. Pass --tokens when the
                                                 agent's result reports its usage.
  log_repair.py summary                          repairs, acceptance rate, minutes and tokens per site
"""
import argparse
import json
import sys
import time
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib.runlog import log_stage
from lib.schema import RUNS_DIR, read_csv, write_csv, run_file

REPAIR_LOG = RUNS_DIR.parent / "repair_log.csv"
COLUMNS = ["date", "run", "site", "mode", "failure", "attempts", "outcome", "minutes", "tokens", "notes"]
MAX_PER_WINDOW, WINDOW_DAYS = 2, 7
BUDGET_USED = 4                                  # exit code of `check` when the site's budget is used up


def repairs_in_window(rows, site, today, days=WINDOW_DAYS):
    """Repairs of this site (any outcome) on or after today - days + 1."""
    since = (today - timedelta(days=days - 1)).isoformat()
    return [r for r in rows if r["site"] == site and r["date"] >= since]


def budget_left(rows, site, today):
    return MAX_PER_WINDOW - len(repairs_in_window(rows, site, today))


def minutes_since_start(run_dir, site, now=None):
    """Minutes since the last `repair` start event for this site in <run>/run_log.json, or None."""
    path = run_file(Path(run_dir), "run_log.json")
    if not path.exists():
        return None
    starts = [e["t"] for e in json.loads(path.read_text()) if e["stage"] == "repair" and e["site"] == site
              and e["event"] == "start"]
    return round(((now or time.time()) - starts[-1]) / 60, 1) if starts else None


def summarize(rows):
    """{site: {"repairs", "accepted", "minutes", "tokens"}} over the whole log."""
    out = {}
    for r in rows:
        s = out.setdefault(r["site"], {"repairs": 0, "accepted": 0, "minutes": 0.0, "tokens": 0})
        s["repairs"] += 1
        s["accepted"] += r["outcome"] == "accepted"
        s["minutes"] += float(r["minutes"] or 0)
        s["tokens"] += int(r["tokens"] or 0)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check"); c.add_argument("company")
    s = sub.add_parser("start"); s.add_argument("run_dir"); s.add_argument("company")
    f = sub.add_parser("finish")
    f.add_argument("run_dir"); f.add_argument("company")
    f.add_argument("--mode", required=True, choices=["repair-extract", "repair-search", "build"])
    f.add_argument("--failure", required=True)
    f.add_argument("--attempts", type=int, required=True)
    f.add_argument("--outcome", required=True, choices=["accepted", "rolled_back", "not_a_layout_change", "stopped"])
    f.add_argument("--tokens", type=int, default=None)
    f.add_argument("--notes", default="")
    sub.add_parser("summary")
    args = ap.parse_args()
    rows = read_csv(REPAIR_LOG)

    if args.cmd == "check":
        used = repairs_in_window(rows, args.company, date.today())
        if len(used) >= MAX_PER_WINDOW:
            print(f"BUDGET USED: {args.company} had {len(used)} repairs in the last {WINDOW_DAYS} days "
                  f"({', '.join(r['date'] + ' ' + r['outcome'] for r in used)}). Do not call the agent; tell the user.")
            sys.exit(BUDGET_USED)
        print(f"OK: {args.company} has {MAX_PER_WINDOW - len(used)} of {MAX_PER_WINDOW} repairs left this {WINDOW_DAYS}-day window.")
    elif args.cmd == "start":
        log_stage(args.run_dir, "repair", args.company, "-", "start", "site-extractor")
        print(f"repair of {args.company} started")
    elif args.cmd == "finish":
        minutes = minutes_since_start(args.run_dir, args.company)
        log_stage(args.run_dir, "repair", args.company, "-", "end", "site-extractor")
        row = {"date": date.today().isoformat(), "run": Path(args.run_dir).name, "site": args.company,
               "mode": args.mode, "failure": args.failure, "attempts": args.attempts, "outcome": args.outcome,
               "minutes": "" if minutes is None else minutes, "tokens": "" if args.tokens is None else args.tokens,
               "notes": args.notes}
        write_csv(REPAIR_LOG, COLUMNS, rows + [row])
        print(f"logged: {args.company} {args.mode} {args.outcome}, {row['minutes'] or '?'} min, "
              f"{row['tokens'] or '?'} tokens -> {REPAIR_LOG}")
    else:
        stats = summarize(rows)
        if not stats:
            print("No repairs logged yet.")
        for site, s in sorted(stats.items()):
            print(f"{site:9} {s['repairs']} repairs, {s['accepted']} accepted, {s['minutes']:.0f} min, "
                  f"{s['tokens'] or 'unknown'} tokens")


if __name__ == "__main__":
    main()
