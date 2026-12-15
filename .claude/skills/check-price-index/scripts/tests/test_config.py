"""knowledge/config/competitors.md and the optional local_settings.json, read through lib/config.py."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import config
from lib.config import ConfigError, expected_locations, read_competitors, read_local_settings


def write(folder, name, text):
    path = Path(folder) / name
    path.write_text(text, encoding="utf-8")
    return path


TABLE = """# Competitors
| Company | Product URL prefix | Own company |
|---|---|---|
| Ours | https://ours.example/product/ | yes |
| Theirs | https://theirs.example/p/ | |
"""


class Competitors(unittest.TestCase):
    def test_the_committed_table_keeps_todays_sites_and_own_company(self):
        self.assertEqual(config.sites(), ["Sayurbox", "Segari", "Astro"])
        self.assertEqual(config.own_company(), "Sayurbox")
        self.assertEqual(config.url_prefixes(), {"Sayurbox": "www.sayurbox.com/product/", "Segari": "segari.id/p/",
                                                 "Astro": "www.astronauts.id/p/"})

    def test_reads_company_prefix_and_own_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            rows = read_competitors(write(tmp, "c.md", TABLE))
        self.assertEqual([(r["company"], r["url_prefix"], r["own"]) for r in rows],
                         [("Ours", "https://ours.example/product/", True), ("Theirs", "https://theirs.example/p/", False)])

    def test_needs_exactly_one_own_company(self):
        with tempfile.TemporaryDirectory() as tmp:
            for table in (TABLE.replace("| yes |", "| |"), TABLE.replace("/p/ | |", "/p/ | yes |")):
                with self.assertRaisesRegex(ConfigError, "exactly one company"):
                    read_competitors(write(tmp, "c.md", table))

    def test_needs_the_three_columns(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ConfigError, "Company \\| Product URL prefix \\| Own company"):
                read_competitors(write(tmp, "c.md", "| Company | Search URL |\n|---|---|\n| Ours | x |\n"))

    def test_a_company_listed_twice_is_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ConfigError, "twice"):
                read_competitors(write(tmp, "c.md", TABLE + "| ours | https://x/ | |\n"))


class LocalSettings(unittest.TestCase):
    def test_a_missing_file_means_no_labels(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(read_local_settings(Path(tmp) / "local_settings.json"), {})
            self.assertEqual(expected_locations(Path(tmp) / "local_settings.json"), {})

    def test_labels_are_lowercased_and_empty_ones_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write(tmp, "local_settings.json",
                         json.dumps({"expected_location": {"Segari": " Rumah Contoh ", "Astro": ""}}))
            self.assertEqual(expected_locations(path), {"segari": "rumah contoh"})

    def test_malformed_json_fails_with_how_to_fix_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write(tmp, "local_settings.json", '{"expected_location": {"Segari": "x",}}')
            with self.assertRaisesRegex(ConfigError, "not valid JSON .* local_settings.example.json"):
                read_local_settings(path)

    def test_a_label_that_is_not_text_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            for data in ({"expected_location": {"Segari": 5}}, {"expected_location": ["x"]}, ["x"]):
                with self.assertRaisesRegex(ConfigError, "expected_location"):
                    read_local_settings(write(tmp, "local_settings.json", json.dumps(data)))

    def test_the_example_file_is_valid_and_sets_no_label(self):
        self.assertEqual(expected_locations(config.LOCAL_SETTINGS_EXAMPLE), {})
        self.assertEqual(set(read_local_settings(config.LOCAL_SETTINGS_EXAMPLE)["expected_location"]), set(config.sites()))


if __name__ == "__main__":
    unittest.main()
