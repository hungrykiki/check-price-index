#!/usr/bin/env python3
"""Build the report and the dashboard from the synthetic demo runs, without Chrome or any site.

  python3 scripts/tools/demo.py              writes demo/output/: runs/<latest>/report.md and dashboard.html
  python3 scripts/tools/demo.py --out DIR    writes to DIR instead

The demo runs (demo/runs/, made by demo/generate.py) are copied into the output folder, the latest is indexed and
reported with the same scripts as a real run, and the dashboard is built from all of them through the output
folder's own history.db. Nothing under projects/ is read or written, and the real history.db is never opened.
"""
import argparse
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import history
from lib.schema import RUNS_DIR, SKILL_DIR, read_csv, run_file, save
from tools import build_dashboard as dash

REPO_DIR = SKILL_DIR.parents[2]
DEMO_RUNS = REPO_DIR / "demo" / "runs"
DEMO_OUT = REPO_DIR / "demo" / "output"
PIPELINE = Path(__file__).resolve().parents[1] / "pipeline"
NOTE = "> **Synthetic demo data.** Every price, item and link in this report is made up; no site was read."
BANNER = ('<p class="sub" style="color:#f25f5c"><strong>Synthetic demo data.</strong> '
          'Every price, item and link on this page is made up; no site was read.</p>')


def mark_report(path):
    """Put the synthetic-data note directly under the report's title."""
    title, _, rest = path.read_text(encoding="utf-8").partition("\n")
    save(path, f"{title}\n\n{NOTE}\n{rest}")


def build(runs_dir=DEMO_RUNS, out_dir=DEMO_OUT):
    """Copy the demo runs into out_dir, report the latest, build the dashboard from all. Returns
    (report path, dashboard path, number of days on the dashboard)."""
    runs_dir, out_dir = Path(runs_dir).resolve(), Path(out_dir).resolve()
    real = RUNS_DIR.parent.resolve()
    if out_dir == real or real in out_dir.parents:
        sys.exit(f"Refusing to write the demo into {out_dir}: that is where real runs live.")
    names = sorted((p.name for p in runs_dir.iterdir() if p.is_dir()), key=history.run_order) if runs_dir.is_dir() else []
    if not names:
        sys.exit(f"No demo runs in {runs_dir}. Make them with: python3 demo/generate.py")

    out_runs, db_path, page = out_dir / "runs", out_dir / "history.db", out_dir / "dashboard.html"
    shutil.rmtree(out_runs, ignore_errors=True)                 # only what this script wrote last time
    db_path.unlink(missing_ok=True)
    shutil.copytree(runs_dir, out_runs)

    latest = out_runs / names[-1]
    comparison = run_file(latest, "comparison.csv")
    subprocess.run([sys.executable, str(PIPELINE / "compute_index.py"), str(run_file(latest, "extracted_prices.csv")),
                    "--out", str(comparison)], check=True)
    subprocess.run([sys.executable, str(PIPELINE / "build_report.py"), str(latest)], check=True)
    report = run_file(latest, "report.md")
    mark_report(report)

    conn = history.connect(db_path)
    try:
        history.rebuild(conn, out_runs)
        shown = {r["keyword"].strip() for name in names for r in read_csv(run_file(out_runs / name, "extracted_prices.csv"))}
        kvi = {k: v for k, v in dash.kvi_table().items() if k in shown}        # only the KVIs the demo has
        data = dash.compact(dash.dashboard_data(conn, kvi, since=""))         # since "": show every demo day
    finally:
        conn.close()
    save(page, dash.render(data).replace("<h1>KVI Price Index</h1>", "<h1>KVI Price Index</h1>\n    " + BANNER, 1))
    return report, page, len(data["days"])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--runs", default=str(DEMO_RUNS), help="folder of demo runs (default demo/runs)")
    ap.add_argument("--out", default=str(DEMO_OUT), help="output folder (default demo/output)")
    args = ap.parse_args()
    report, page, days = build(args.runs, args.out)
    print(f"\nreport:    {report}\ndashboard: {page} ({days} day{'s' if days != 1 else ''})")


if __name__ == "__main__":
    main()
