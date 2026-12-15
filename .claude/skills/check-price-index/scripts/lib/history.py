"""The price history: projects/check-price-index/history.db (SQLite), one copy of every run's selected rows.

The run folders stay the source of truth; this database is derived from them and can be rebuilt at any time
(load_history.py rebuild). It exists so questions across runs (the dashboard) do not have to scan every folder.

Tables
  runs      one row per run: run, date, mode (daily/weekly), sites, complete (all sites read), lead (the report's
            commentary as written at the time), loaded_at
  prices    one row per selected item of a run, with the extracted_prices.csv columns, so compute_index reads it
            exactly as it reads a run folder
  locations one row per (run, company) the run read: whether the script verified the delivery location (the
            address itself is never stored)
  misses    one row per item a run tried and failed to read (run, company, keyword, tier regular/economy, reason),
            so "we sell it but have no data this time" is not mistaken for "we do not sell it"
"""
import json
import sqlite3
import time
from pathlib import Path

from lib.config import sites
from lib.kvi import current_id
from lib.schema import EXTRACT_COLUMNS, RUNS_DIR, read_csv, run_file

HISTORY_DB = RUNS_DIR.parent / "history.db"
SITES = tuple(sites())            # a run is complete when it read every company in competitors.md
PRICE_COLUMNS = [c for c in EXTRACT_COLUMNS if c != "run_date"]


def connect(path=HISTORY_DB):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript(f"""
        CREATE TABLE IF NOT EXISTS runs (run TEXT PRIMARY KEY, date TEXT, mode TEXT, sites TEXT, complete INTEGER,
                                         lead TEXT, loaded_at REAL);
        CREATE TABLE IF NOT EXISTS prices (run TEXT, {", ".join(c + " TEXT" for c in PRICE_COLUMNS)});
        CREATE TABLE IF NOT EXISTS locations (run TEXT, company TEXT, ok INTEGER);
        CREATE TABLE IF NOT EXISTS misses (run TEXT, company TEXT, keyword TEXT, tier TEXT, reason TEXT);
        CREATE INDEX IF NOT EXISTS prices_run ON prices(run);
        CREATE INDEX IF NOT EXISTS prices_keyword ON prices(keyword);
    """)
    return conn


def report_lead(run_dir):
    """The commentary Claude added under the report's title, or ''."""
    path = run_file(run_dir, "report.md")
    if not path.exists():
        return ""
    text = path.read_text(encoding="utf-8")
    body = text[text.index("\n") + 1:] if "\n" in text else ""
    return body[:body.index("Run date:")].strip() if "Run date:" in body else ""


def run_misses(run_dir):
    """[(company, keyword, tier, reason)] for items the run tried and failed to read: the daily collector's failures
    (a whole pair) and economy warnings, and the weekly read step's problems."""
    out = []
    status = run_file(run_dir, "collect_status.json")
    if status.exists():
        data = json.loads(status.read_text(encoding="utf-8"))
        for f in data.get("failures", []):
            if f.get("keyword") not in (None, "-"):
                out.append((f["company"], f["keyword"].strip(), "regular", f"{f.get('type')}: {f.get('detail', '')}"[:200]))
        for w in data.get("warnings", []):
            if "economy item not collected" in (w.get("detail") or ""):
                out.append((w["company"], w["keyword"].strip(), "economy", w["detail"][:200]))
    problems = run_file(run_dir, "read_problems.json")
    if problems.exists():
        for line in json.loads(problems.read_text(encoding="utf-8")):
            head, _, reason = line.partition(": ")
            parts = [x.strip() for x in head.split("/")]
            if len(parts) == 3:
                out.append((parts[0], parts[1], "economy" if parts[2] == "economy" else "regular", reason[:200]))
    return out


def run_locations(run_dir):
    """{company: location verified (bool)} from the run's status files (daily collect_status.json, weekly
    capture_status.json); a company in both counts as verified only if both say so."""
    out = {}
    for name, sites_of in (("collect_status.json", lambda d: d.get("sites", {})), ("capture_status.json", lambda d: d)):
        path = run_file(run_dir, name)
        if path.exists():
            for company, info in sites_of(json.loads(path.read_text(encoding="utf-8"))).items():
                if isinstance(info, dict) and "location_ok" in info:
                    ok = bool(info["location_ok"]) or bool(info.get("location_accepted"))   # accepted by the user
                    out[company] = out.get(company, True) and ok
    return out


def load_run(conn, run_dir):
    """Replace one run's rows with what its folder holds now. Returns the run's row as a dict, or None if the folder
    has no selected rows."""
    run_dir = Path(run_dir)
    rows = [{**r, "keyword": current_id(r.get("keyword"))} for r in read_csv(run_file(run_dir, "extracted_prices.csv"))
            if (r.get("selected") or "").strip().upper() == "Y"]                 # keywords under today's KVI ids
    conn.execute("DELETE FROM runs WHERE run = ?", (run_dir.name,))
    conn.execute("DELETE FROM prices WHERE run = ?", (run_dir.name,))
    conn.execute("DELETE FROM locations WHERE run = ?", (run_dir.name,))
    conn.execute("DELETE FROM misses WHERE run = ?", (run_dir.name,))
    if not rows:
        conn.commit()
        return None
    sites = sorted({r.get("company") for r in rows if r.get("company")})
    run = {"run": run_dir.name, "date": run_dir.name[:10],
           "mode": "weekly" if run_file(run_dir, "raw_tiles.json").exists() else "daily",
           "sites": json.dumps(sites), "complete": int(set(SITES) <= set(sites)), "lead": report_lead(run_dir),
           "loaded_at": time.time()}
    conn.execute("INSERT INTO runs VALUES (:run, :date, :mode, :sites, :complete, :lead, :loaded_at)", run)
    conn.executemany(f"INSERT INTO prices VALUES (?, {', '.join('?' for _ in PRICE_COLUMNS)})",
                     [(run_dir.name, *[r.get(c, "") or "" for c in PRICE_COLUMNS]) for r in rows])
    conn.executemany("INSERT INTO locations VALUES (?, ?, ?)", [(run_dir.name, c, int(ok)) for c, ok in run_locations(run_dir).items()])
    conn.executemany("INSERT INTO misses VALUES (?, ?, ?, ?, ?)", [(run_dir.name, c, current_id(k), t, why) for c, k, t, why in run_misses(run_dir)])
    conn.commit()
    return run


def rebuild(conn, runs_dir=RUNS_DIR):
    """Reload every run folder. Returns (loaded, empty) counts."""
    conn.executescript("DELETE FROM runs; DELETE FROM prices; DELETE FROM locations; DELETE FROM misses;")
    loaded = empty = 0
    for run_dir in sorted(p for p in Path(runs_dir).iterdir() if p.is_dir()):
        if load_run(conn, run_dir):
            loaded += 1
        else:
            empty += 1
    return loaded, empty


def run_order(name):
    """2026-10-02_10 sorts after 2026-10-02_9."""
    date, _, n = name.partition("_")
    return date, int(n) if n.isdigit() else 0


def runs(conn, complete_only=True):
    sql = "SELECT * FROM runs" + (" WHERE complete = 1" if complete_only else "")
    return sorted((dict(r) for r in conn.execute(sql)), key=lambda r: run_order(r["run"]))


def run_rows(conn, run):
    """The run's selected rows as extracted_prices.csv dicts."""
    return [{k: r[k] for k in PRICE_COLUMNS} for r in conn.execute("SELECT * FROM prices WHERE run = ?", (run,))]


def unverified(conn, run):
    """Companies whose delivery location the run could not verify."""
    return [r["company"] for r in conn.execute("SELECT company FROM locations WHERE run = ? AND ok = 0", (run,))]


def misses(conn, run):
    """{(company, keyword, tier): reason} for one run."""
    return {(r["company"], r["keyword"], r["tier"]): r["reason"] for r in conn.execute("SELECT * FROM misses WHERE run = ?", (run,))}
