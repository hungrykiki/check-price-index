"""The delivery-location check (lib/location.py): change detection by default, a label check when one is set.
Every address here is made up."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib.location import assess, describe, last_location, location_key, mark_accepted
from lib.schema import run_file, save
from pipeline.build_report import render
from pipeline.qa_checks import Report, check_collector_status

HOME = "Dikirim Hari ini ke Rumah Contoh"
HOME_TOMORROW = "Dikirim Besok ke Rumah Contoh"
OTHER = "Dikirim Hari ini ke Kantor Contoh"


def daily_run(runs, name, company, **info):
    save(run_file(runs / name, "collect_status.json"), json.dumps({"sites": {company: info}}))


def weekly_run(runs, name, company, **info):
    save(run_file(runs / name, "capture_status.json"), json.dumps({company: info}))


class Assess(unittest.TestCase):
    def test_first_run_records_and_passes(self):
        self.assertEqual(assess(HOME), {"text": HOME, "previous": None, "ok": True, "state": "first"})

    def test_unchanged_passes(self):
        self.assertEqual(assess(HOME, previous=HOME)["state"], "same")
        self.assertTrue(assess(HOME, previous=HOME)["ok"])

    def test_a_different_delivery_time_is_not_a_change(self):
        self.assertTrue(assess(HOME_TOMORROW, previous=HOME)["ok"])
        segari = "Dikirim ke Rumah Contoh Hari ini 10 - 30 Menit Tiba"
        self.assertTrue(assess("Dikirim ke Rumah Contoh Hari ini 1 jam sampai", previous=segari)["ok"])
        self.assertEqual(location_key(segari), "ke rumah contoh")

    def test_changed_stops_with_old_and_new(self):
        result = assess(OTHER, previous=HOME)
        self.assertEqual((result["ok"], result["state"], result["previous"]), (None, "changed", HOME))
        info = {"location_text": result["text"], "location_ok": result["ok"], "location_state": result["state"],
                "location_previous": result["previous"]}
        self.assertEqual(describe(info), f"delivery location changed: was '{HOME}', now '{OTHER}'")

    def test_label_set_and_matching_passes_whatever_came_before(self):
        result = assess(OTHER, label="kantor contoh", previous=HOME)
        self.assertEqual((result["ok"], result["state"]), (True, "match"))

    def test_label_set_and_not_matching_blocks(self):
        result = assess(HOME, label="kantor contoh", previous=HOME)
        self.assertEqual((result["ok"], result["state"]), (False, "mismatch"))

    def test_nothing_read_is_unverified(self):
        for text in ("", None, "Dikirim Besok"):        # a header with only the delivery time names no address
            self.assertEqual(assess(text, previous=HOME)["state"], "unread")
            self.assertIsNone(assess(text, previous=HOME)["ok"])


class LastLocation(unittest.TestCase):
    def test_compares_with_the_latest_reading_that_passed_or_was_accepted(self):
        with tempfile.TemporaryDirectory() as tmp:
            runs = Path(tmp)
            daily_run(runs, "2026-12-01_1", "Segari", location_text=HOME, location_ok=True)
            daily_run(runs, "2026-12-02_1", "Segari", location_text=OTHER, location_ok=None, location_state="changed")
            self.assertEqual(last_location("Segari", runs, "2026-12-03_1"), HOME)   # a change never accepted
            self.assertIsNone(last_location("Astro", runs, "2026-12-03_1"))
            self.assertIsNone(last_location("Segari", runs, "2026-12-01_1"))      # only earlier runs count
            self.assertEqual(mark_accepted(runs / "2026-12-02_1", ["Segari"]), ["Segari"])
            self.assertEqual(last_location("Segari", runs, "2026-12-03_1"), OTHER)

    def test_weekly_runs_count_and_run_numbers_sort_as_numbers(self):
        with tempfile.TemporaryDirectory() as tmp:
            runs = Path(tmp)
            weekly_run(runs, "2026-12-01_9", "Astro", location_text=HOME, location_ok=True)
            weekly_run(runs, "2026-12-01_10", "Astro", location_text=OTHER, location_ok=True)
            self.assertEqual(last_location("Astro", runs, "2026-12-02_1"), OTHER)

    def test_nothing_is_marked_for_a_site_that_passed(self):
        with tempfile.TemporaryDirectory() as tmp:
            runs = Path(tmp)
            daily_run(runs, "2026-12-01_1", "Segari", location_text=HOME, location_ok=True)
            self.assertEqual(mark_accepted(runs / "2026-12-01_1", ["Segari"]), [])


class Gates(unittest.TestCase):
    def test_qa_stops_a_changed_location_with_old_and_new_unless_accepted(self):
        status = {"sites": {"Segari": {"ok": 1, "location_text": OTHER, "location_ok": None,
                                       "location_state": "changed", "location_previous": HOME}}}
        report = Report(["Segari"])
        check_collector_status(report, status, {("Segari", "telur")})
        self.assertEqual(report.sites["Segari"]["failure_type"], "unverified")
        self.assertIn(f"was '{HOME}', now '{OTHER}'", report.sites["Segari"]["reasons"][0])
        accepted = Report(["Segari"])
        check_collector_status(accepted, status, {("Segari", "telur")}, {"Segari"})
        self.assertEqual(accepted.sites["Segari"]["status"], "pass")

    def test_report_lists_locations_recorded_for_the_first_time(self):
        status = {"sites": {"Segari": {"location_text": HOME, "location_ok": True, "location_state": "first"},
                            "Astro": {"location_text": OTHER, "location_ok": True, "location_state": "same"}}}
        text = render("2026-12-01_1", [], [], [status], None, "Sayurbox")
        self.assertIn(f"Delivery location recorded for the first time (later runs stop if it changes):\n- Segari: {HOME}", text)
        self.assertNotIn("- Astro:", text)


if __name__ == "__main__":
    unittest.main()
