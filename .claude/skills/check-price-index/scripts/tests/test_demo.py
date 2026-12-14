"""The demo: synthetic runs in, report and dashboard out, end to end, without touching real runs."""
import datetime
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import history
from lib.schema import RUNS_DIR, read_csv, run_file
from tools import demo
from tools.build_dashboard import keyword_data


def snapshot(path):
    """What exists under a folder, with modification times, to show nothing there changed."""
    path = Path(path)
    if not path.exists():
        return None
    return sorted((str(p), p.stat().st_mtime_ns) for p in [path, *path.rglob("*")])


class DemoData(unittest.TestCase):
    """The committed demo runs carry every case the demo is meant to show."""

    @classmethod
    def setUpClass(cls):
        cls.runs = sorted(p for p in demo.DEMO_RUNS.iterdir() if p.is_dir())
        cls.rows = [r for run in cls.runs for r in read_csv(run_file(run, "extracted_prices.csv"))]

    def test_three_full_weeks_of_runs_on_three_sites(self):
        self.assertEqual(len(self.runs), 21)
        first, last = (datetime.date.fromisoformat(r.name[:10]) for r in (self.runs[0], self.runs[-1]))
        self.assertEqual((first.isoweekday(), last.isoweekday()), (1, 7), "Monday to Sunday")
        self.assertEqual({r["company"] for r in self.rows}, {"Sayurbox", "Segari", "Astro"})
        self.assertTrue(6 <= len({r["keyword"] for r in self.rows}) <= 9)

    def test_one_kvi_index_moves_over_the_period(self):
        first, last = (keyword_data(read_csv(run_file(r, "extracted_prices.csv"))) for r in (self.runs[0], self.runs[-1]))
        moves = {k: last[k]["index"] - first[k]["index"] for k in first if first[k]["index"] and last.get(k, {}).get("index")}
        self.assertGreaterEqual(max(abs(m) for m in moves.values()), 15, moves)

    def test_every_item_is_marked_made_up(self):
        for r in self.rows:
            self.assertIn("(demo)", r["sku_name"])
            self.assertTrue(r["capture_ref"].startswith("https://example.com/demo/"))

    def test_the_cases_the_demo_shows(self):
        self.assertTrue(any(r["subvariant"] == "economy" for r in self.rows), "an economy item")
        self.assertTrue(any(r["gated_price"] and r["gate_min_spend"] for r in self.rows), "a spend-gated promo")
        self.assertTrue(any(r["confidence"] == "low" for r in self.rows), "a low-confidence match")
        self.assertTrue(any("backup used (primary: out_of_stock)" in r["notes"] for r in self.rows), "a sold-out item")


class DemoBuild(unittest.TestCase):
    def test_builds_report_and_dashboard_into_a_temp_folder_only(self):
        before = snapshot(RUNS_DIR.parent), snapshot(history.HISTORY_DB)
        with tempfile.TemporaryDirectory() as tmp:
            report, page, days = demo.build(demo.DEMO_RUNS, tmp)
            self.assertEqual(report.parent.parent, Path(tmp).resolve() / "runs")
            text = report.read_text(encoding="utf-8")
            self.assertTrue(text.startswith("# Competitor Price Benchmark: 2026-12-13_1\n\n> **Synthetic demo data.**"))
            self.assertIn("## Summary", text)
            self.assertEqual(days, 21)
            html = page.read_text(encoding="utf-8")
            self.assertIn("Synthetic demo data.", html)
            self.assertNotIn("__DATA__", html)
            self.assertTrue((Path(tmp) / "history.db").exists())
        self.assertEqual((snapshot(RUNS_DIR.parent), snapshot(history.HISTORY_DB)), before)
        self.assertFalse(any(run_file(r, "report.md").exists() for r in demo.DEMO_RUNS.iterdir()), "demo/runs untouched")

    def test_refuses_to_write_where_real_runs_live(self):
        with self.assertRaises(SystemExit):
            demo.build(demo.DEMO_RUNS, RUNS_DIR.parent / "demo-output")


if __name__ == "__main__":
    unittest.main()
