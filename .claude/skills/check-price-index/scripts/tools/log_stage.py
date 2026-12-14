#!/usr/bin/env python3
"""Append a stage event to <run>/run_log.json (timing is a proxy for cost).

Usage: python3 scripts/tools/log_stage.py <run> <stage> <site> <keyword> <start|end> [method]
The pipeline scripts log their own collect and extract stages; use this for the others (compute, report).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib.runlog import log_stage

if __name__ == "__main__":
    if len(sys.argv) < 6:
        sys.exit(__doc__)
    run, stage, site, keyword, event = sys.argv[1:6]
    log_stage(run, stage, site, keyword, event, sys.argv[6] if len(sys.argv) > 6 else "")
