"""Stage timing log: <run>/run_log.json, a list of start/end events used as a proxy for cost."""
import json
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from lib.schema import run_file, save


_LOCK = threading.Lock()        # log_stage reads and rewrites the file; sites may log from separate threads


def log_stage(run_dir, stage, site="-", keyword="-", event="start", method=""):
    path = run_file(Path(run_dir), "run_log.json")
    with _LOCK:
        rows = json.loads(path.read_text()) if path.exists() else []
        rows.append({"t": time.time(), "stage": stage, "site": site, "keyword": keyword,
                     "event": event, "method": method})
        save(path, json.dumps(rows))


@contextmanager
def stage(run_dir, name, site="-", method=""):
    """Log a start event now and an end event when the block exits."""
    log_stage(run_dir, name, site, "-", "start")
    try:
        yield
    finally:
        log_stage(run_dir, name, site, "-", "end", method)
