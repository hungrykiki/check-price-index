#!/usr/bin/env python3
"""Create the next run folder, projects/check-price-index/runs/YYYY-MM-DD_<n>, and print its paths.

<n> is the next free number for today, so several runs in one day never collide.
Prints RUN_ID and RUN_DIR.
"""
import re
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib.schema import RUNS_DIR


def next_run_id(runs_dir, today):
    used = [int(m.group(1)) for p in runs_dir.iterdir() if (m := re.fullmatch(rf"{today}_(\d+)", p.name))]
    return f"{today}_{max(used, default=0) + 1}"


if __name__ == "__main__":
    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    run_id = next_run_id(RUNS_DIR, date.today().isoformat())
    (RUNS_DIR / run_id).mkdir()
    print(f"RUN_ID={run_id}")
    print(f"RUN_DIR={RUNS_DIR / run_id}")
