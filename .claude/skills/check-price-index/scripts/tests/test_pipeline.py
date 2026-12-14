import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sites.astro import _pack_size
from pipeline.build_report import flags_section, gated_section, items_table, rp, summary
from pipeline.collect_pinned import confidence_of, split_gated_price, split_roles, verify_size
from pipeline.compute_index import build_items, index_keyword, regular_index
from lib.search import classify_exception, search_problem
from tools.test_search import known_answer_result
from tools.log_repair import MAX_PER_WINDOW, budget_left, minutes_since_start, summarize
from pipeline.weekly_select import size_fit, changes, chip_candidates, several_sizes, spec_band, tile_fit, typical_band, validate
from pipeline.weekly_run import capture_gate, pages_to_read
from pipeline.weekly_capture import mark_unselectable, remember_reads, split_reads
from pipeline.qa_checks import Report, check_collector_status, check_rows, sku_baseline, sku_key


def row(company, keyword, price, qty, unit, **extra):
    return {"company": company, "keyword": keyword, "sku_name": f"{company} {keyword}", "price_final": str(price),
            "pack_size_value": str(qty), "pack_size_unit": unit, "confidence": "high", **extra}


def index_of(rows, **kw):
    warnings = []
    items = build_items(rows, 100, 100, warnings)
    out, summary = index_keyword("k", items, "Sayurbox", kw.get("include_us", False), warnings, kw.get("exclude_economy", False))
    return out, summary, warnings


class ComputeIndex(unittest.TestCase):
    def test_index_against_cheapest_competitor(self):
        out, summary, _ = index_of([row("Sayurbox", "k", 6000, 100, "g"), row("A", "k", 5000, 100, "g"),
                                    row("B", "k", 6500, 100, "g")])
        ours = next(r for r in out if r["company"] == "Sayurbox")
        self.assertEqual(ours["price_index"], 120.0)
        self.assertEqual(summary[2], "Sayurbox vs A")

    def test_pack_sizes_are_normalized(self):
        out, _, _ = index_of([row("Sayurbox", "k", 8100, 500, "g"), row("A", "k", 2000, 0.1, "kg")])
        self.assertEqual(next(r for r in out if r["company"] == "Sayurbox")["price_index"], 81.0)

    def test_gated_promo_changes_only_the_gated_index(self):
        out, _, _ = index_of([row("Sayurbox", "k", 2000, 10, "pcs"),
                              row("A", "k", 2400, 10, "pcs", gated_price="500")])
        ours = next(r for r in out if r["company"] == "Sayurbox")
        self.assertEqual(ours["price_index"], 83.3)
        self.assertEqual(ours["price_index_with_gates"], 400.0)

    def test_mixed_unit_classes_get_no_index(self):
        out, summary, warnings = index_of([row("Sayurbox", "k", 2000, 10, "pcs"), row("A", "k", 20000, 1, "kg")])
        self.assertIsNone(summary)
        self.assertTrue(all(r["comparable"] == "N" for r in out))
        self.assertTrue(any("mixes unit classes" in w for w in warnings))

    def test_unusable_row_is_reported_not_guessed(self):
        _, _, warnings = index_of([row("Sayurbox", "k", 2000, "", "g"), row("A", "k", 2000, 100, "g")])
        self.assertTrue(any("Cannot normalize" in w for w in warnings))


class EconomyItems(unittest.TestCase):
    rows = [row("Sayurbox", "k", 6200, 100, "g"), row("Segari", "k", 5900, 100, "g"),
            row("Segari", "k", 5100, 110, "g", subvariant="economy", sku_name="Segari k Ekonomis")]

    def test_competitor_economy_item_competes_in_the_index(self):
        out, summary, _ = index_of(self.rows)
        ours = next(r for r in out if r["company"] == "Sayurbox")
        self.assertEqual(ours["price_index"], 133.7)
        self.assertEqual(ours["lowest_competitor_sku"], "Segari k Ekonomis")
        self.assertEqual(summary[2], "Sayurbox vs Segari (economy)")

    def test_exclude_economy_compares_regular_items_only(self):
        out, summary, _ = index_of(self.rows, exclude_economy=True)
        self.assertEqual(next(r for r in out if r["company"] == "Sayurbox")["price_index"], 105.1)
        self.assertEqual(summary[2], "Sayurbox vs Segari")

    def test_our_own_economy_item_counts_too(self):
        rows = [row("Sayurbox", "k", 6200, 100, "g"), row("Sayurbox", "k", 5000, 100, "g", subvariant="economy", sku_name="S k Ekonomis"),
                row("A", "k", 5000, 100, "g")]
        out, summary, _ = index_of(rows)
        self.assertEqual([r["price_index"] for r in out if r["company"] == "Sayurbox"], ["", 100.0])   # indexed on the cheaper item
        self.assertEqual(summary[2], "Sayurbox (economy) vs A")

    def test_exclude_economy_drops_both_sides(self):
        rows = [row("Sayurbox", "k", 6200, 100, "g"), row("Sayurbox", "k", 5000, 100, "g", subvariant="economy"),
                row("A", "k", 5000, 100, "g"), row("A", "k", 4000, 100, "g", subvariant="economy")]
        out, summary, _ = index_of(rows, exclude_economy=True)
        self.assertEqual(next(r for r in out if r["company"] == "Sayurbox" and r["subvariant"] == "")["price_index"], 124.0)
        self.assertEqual(summary[2], "Sayurbox vs A")


def report_item(company, keyword, unit_price, **extra):
    base = {"keyword": keyword, "company": company, "sku_name": f"{company} {keyword}", "subvariant": "", "chip_label": "",
            "unit_price": str(unit_price), "unit_label": "per 100 g", "gated_unit_price": "", "gated_price": "",
            "gate_condition": "", "price_final": str(unit_price), "price_list": "", "price_index": "",
            "price_index_with_gates": "", "lowest_competitor": "", "lowest_competitor_sku": "", "confidence": "high",
            "pack_size_raw": "100 g", "lowest_is_economy": False}
    return {**base, **extra}


class BuildReport(unittest.TestCase):
    def test_money_format(self):
        self.assertEqual(rp(12900), "Rp 12,900")
        self.assertEqual(rp("1930.0"), "Rp 1,930")

    def test_summary_counts_and_biggest_gap(self):
        rows = [report_item("Sayurbox", "a", 90, price_index="90.0", price_index_with_gates="90.0", lowest_competitor="X"),
                report_item("Sayurbox", "b", 103, price_index="103.0", price_index_with_gates="103.0", lowest_competitor="X"),
                report_item("Sayurbox", "c", 130, price_index="130.0", price_index_with_gates="130.0", lowest_competitor="X")]
        text = summary(rows, "Sayurbox")
        self.assertIn("**107.7**", text)
        self.assertIn("cheapest (index below 100): 1 of 3", text)
        self.assertIn("parity (index 100 to 105): 1", text)
        self.assertIn("c (130.0, vs X", text)

    def test_summary_leads_with_gated_promos(self):
        rows = [report_item("Sayurbox", "a", 100, price_index="90.0", price_index_with_gates="150.0", lowest_competitor="X",
                            gated_lowest=report_item("Y", "a", 60, gated_unit_price="60")),
                report_item("Sayurbox", "b", 100, price_index="110.0", price_index_with_gates="110.0", lowest_competitor="X")]
        text = summary(rows, "Sayurbox")
        self.assertIn("**130.0**", text)
        self.assertIn("without gated promos: 100.0", text)
        self.assertIn("a (150.0, vs Y min-spend promo", text)

    def test_gated_promos_and_caps_are_listed_separately(self):
        items = [report_item("Segari", "telur", 2390, gated_price="5000", price_final="23900", gate_condition="min spend Rp119.000"),
                 report_item("Sayurbox", "bawang putih", 5700, gate_condition="per-order cap: Maks 5")]
        text = gated_section(items)
        self.assertIn("| Segari | telur | Rp 23,900 | Rp 5,000 | 79% |", text)
        self.assertIn("Per-order caps", text)
        self.assertIn("Sayurbox bawang putih", text)
        self.assertEqual(gated_section([report_item("A", "k", 1)]), "None found.")

    def test_economy_item_is_marked_in_the_table(self):
        items = [report_item("Sayurbox", "k", 6200, price_index="133.7", price_index_with_gates="133.7",
                             lowest_competitor="Segari", lowest_competitor_sku="Segari k Ekonomis"),
                 report_item("Segari", "k", 4636, subvariant="economy")]
        text = items_table({"k": items}, ["Sayurbox", "Segari"], "Sayurbox")
        self.assertIn("Rp 4,636 economy", text)
        self.assertIn("**133.7**", text)
        self.assertNotIn("Comparable spec", text)                      # the spec is an internal note

    def test_flags_report_missing_index_and_failures(self):
        items = [report_item("Segari", "beras", 1690)]
        text = flags_section(items, [], [{"failures": [{"company": "Segari", "keyword": "x", "type": "blocked", "detail": "d"}]}], None)
        self.assertIn("No index computed", text)
        self.assertIn("beras", text)
        self.assertIn("Segari x: blocked (d)", text)


class AstroExtractor(unittest.TestCase):
    class Page:
        def __init__(self, url):
            self.url = url

    def test_pack_size_from_structured_data(self):
        html = '<script type="application/ld+json">{"@type": "Product", "description": "Telur Ayam Negeri Astro Farm 10butir tersedia di ASTRO! Belanja"}</script>'
        self.assertEqual(_pack_size(self.Page("https://x/p/telur-1722"), html), "10butir")

    def test_pack_size_falls_back_to_the_url_slug(self):
        self.assertEqual(_pack_size(self.Page("https://www.astronauts.id/p/dada-ayam-boneless-astro-farm-450-550gram-24120?locationId=1"), ""), "450-550gram")
        self.assertIsNone(_pack_size(self.Page("https://www.astronauts.id/p/something-24120"), ""))


class VerifySize(unittest.TestCase):
    pin = {"pack_size_value": "250", "pack_size_unit": "g"}

    def test_pin_inside_page_range_passes(self):
        self.assertEqual(verify_size(self.pin, {"pack_size_text": "220 - 280 gram / pack"}, "Ikan Dori Fillet", "")[0], "ok")

    def test_nett_label_does_not_cause_a_mismatch(self):
        self.assertEqual(verify_size(self.pin, {"pack_size_text": "220 - 280 gram / pack Nett 132gr"}, "Ikan", "")[0], "ok")

    def test_wrong_pin_is_a_mismatch(self):
        self.assertEqual(verify_size({"pack_size_value": "1000", "pack_size_unit": "g"},
                                     {"pack_size_text": "220 - 280 gram / pack"}, "Ikan", "")[0], "mismatch")

    def test_chip_is_used_when_the_page_has_no_size_text(self):
        self.assertEqual(verify_size({"pack_size_value": "150", "pack_size_unit": "g"}, {}, "Cabai", "150 g")[0], "ok")

    def test_bundle_chip_and_missing_size_are_unknown(self):
        self.assertEqual(verify_size(self.pin, {}, "Ikan", "Bundle - 3 x Ikan 250 gram")[0], "unknown")
        self.assertEqual(verify_size(self.pin, {}, "Boneless Dada Ayam", "")[0], "unknown")


class CollectorRules(unittest.TestCase):
    def test_confidence(self):
        verified = {"disagreement": False, "size_verified": True}
        self.assertEqual(confidence_of(verified, "primary"), "high")
        self.assertEqual(confidence_of(verified, "backup"), "medium")
        self.assertEqual(confidence_of({"disagreement": False, "size_verified": False}, "primary"), "medium")
        self.assertEqual(confidence_of({"disagreement": False, "size_verified": False}, "backup"), "low")
        self.assertEqual(confidence_of({"disagreement": True, "size_verified": True}, "primary"), "low")

    def test_economy_role_is_judged_like_the_primary_and_is_not_a_fallback(self):
        verified = {"disagreement": False, "size_verified": True}
        self.assertEqual(confidence_of(verified, "economy"), "high")
        chain, economy = split_roles([{"role": "primary"}, {"role": "economy"}, {"role": "backup"}])
        self.assertEqual([p["role"] for p in chain], ["primary", "backup"])
        self.assertEqual([p["role"] for p in economy], ["economy"])

    def test_an_economy_row_does_not_cover_a_pair(self):
        report = Report(["Segari"])
        rows = [{"company": "Segari", "keyword": "k", "price_final": "5100", "pack_size_value": "110", "subvariant": "economy"}]
        check_rows(report, rows, {("Segari", "k")})
        self.assertEqual(report.fallback, [["Segari", "k", "no row collected"]])

    def test_gated_price_is_split_from_the_everyday_price(self):
        notes = []
        self.assertEqual(split_gated_price({"price_final": 5000, "price_list": 23900, "gate_min_spend": 119000}, notes), (23900, 5000))
        self.assertEqual(split_gated_price({"price_final": 5000, "price_list": 5000, "gate_min_spend": 119000}, notes), (5000, ""))
        self.assertEqual(split_gated_price({"price_final": 5000, "price_list": 5500}, notes), (5000, ""))
        self.assertEqual(len(notes), 1)


class Baseline(unittest.TestCase):
    def make_run(self, root, name, price, confidence="high"):
        folder = Path(root) / name
        folder.mkdir()
        with open(folder / "extracted_prices.csv", "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=["company", "keyword", "sku_name", "price_final", "selected", "confidence"])
            w.writeheader()
            w.writerow({"company": "A", "keyword": "k", "sku_name": "x", "price_final": price, "selected": "Y", "confidence": confidence})
        return folder

    def test_baseline_is_the_median_of_the_last_runs_and_skips_low_confidence(self):
        with tempfile.TemporaryDirectory() as root:
            for name, price, conf in [("2026-10-01_1", 100, "high"), ("2026-10-02_1", 5000, "low"),
                                      ("2026-10-02_2", 110, "high"), ("2026-10-03_1", 120, "high")]:
                self.make_run(root, name, price, conf)
            current = Path(root) / "2026-10-04_1"
            current.mkdir()
            median, names = sku_baseline(current)[("A", "k", "x", "")]
            self.assertEqual(median, 110)
            self.assertEqual(names, ["2026-10-03_1", "2026-10-02_2", "2026-10-01_1"])


class DriftKey(unittest.TestCase):
    def test_two_pack_sizes_with_one_name_are_different_skus(self):
        """2026-10-09_4: the 150 g backup was compared with the 100 g primary's baseline (a false 44% move)."""
        row = lambda url: {"company": "Astro", "keyword": "cabe merah", "sku_name": "Cabe Merah Keriting Astro Farm",
                           "chip_label": "", "capture_ref": url}
        self.assertNotEqual(sku_key(row("https://www.astronauts.id/p/cabe-merah-keriting-astro-farm-100gram-36438")),
                            sku_key(row("https://www.astronauts.id/p/cabe-merah-keriting-astro-farm-150gram-3392")))


class RegularIndex(unittest.TestCase):
    def test_gap_from_an_economy_item_disappears_on_regular_items(self):
        """2026-10-09_4 bawang merah: 122.9 overall against Segari's economy item, 87.7 on regular items."""
        item = lambda site, price, sub="": {"company": site, "unit_price": price, "unit_class": "weight",
                                            "subvariant": sub, "sku_name": f"{site} {sub}"}
        items = [item("Sayurbox", 5700), item("Segari", 6500), item("Segari", 4636, "economy"), item("Astro", 6651)]
        index, lowest = regular_index(items, "Sayurbox", include_us=False)
        self.assertEqual(index, 87.7)
        self.assertEqual(lowest["company"], "Segari")

    def test_no_regular_item_on_one_side(self):
        item = lambda site, sub: {"company": site, "unit_price": 100, "unit_class": "weight", "subvariant": sub, "sku_name": site}
        self.assertIsNone(regular_index([item("Sayurbox", ""), item("Segari", "economy")], "Sayurbox", include_us=False))


class LocationCheck(unittest.TestCase):
    """Prices depend on the delivery address, so an unverified location stops the run."""

    def status(self, ok, text="Dikirim ke Rumah"):
        return {"sites": {"Segari": {"ok": 3, "failed": 0, "disagreements": 0, "location_text": text, "location_ok": ok}},
                "failures": [], "warnings": []}

    def test_unverified_location_fails_the_site(self):
        report = Report(["Segari"])
        check_collector_status(report, self.status(None, ""), {("Segari", "telur")})
        self.assertEqual(report.sites["Segari"]["failure_type"], "unverified")
        self.assertEqual(report.overall(), "fail")

    def test_user_can_accept_an_unverified_location_for_one_run(self):
        report = Report(["Segari"])
        check_collector_status(report, self.status(None, ""), {("Segari", "telur")}, accepted={"Segari"})
        self.assertEqual(report.overall(), "pass")
        self.assertTrue(any("accepted by the user" in w for w in report.warnings))

    def test_verified_location_passes(self):
        report = Report(["Segari"])
        check_collector_status(report, self.status(True), {("Segari", "telur")})
        self.assertEqual(report.overall(), "pass")
        self.assertEqual(report.warnings, [])

    def test_mismatch_is_still_blocked(self):
        report = Report(["Segari"])
        check_collector_status(report, self.status(False, "Dikirim ke Kantor"), {("Segari", "telur")})
        self.assertEqual(report.sites["Segari"]["failure_type"], "blocked")

    def test_report_flags_sites_that_failed_qa(self):
        qa = {"sites": {"Astro": {"status": "fail", "failure_type": "unverified", "reasons": ["delivery location not verified ('')"]}},
              "fallback_pairs": [], "warnings": []}
        text = flags_section([report_item("Segari", "beras", 1690)], [], [], qa)
        self.assertIn("Astro: unverified", text)


class SearchFailures(unittest.TestCase):
    """A search that loads but yields no usable tiles is a layout failure the repair agent can fix."""

    def test_usable_tiles_pass(self):
        self.assertEqual(search_problem([{"name": "Telur", "price": 19300}]), (None, None))

    def test_no_tiles_is_layout(self):
        self.assertEqual(search_problem([])[1], "layout")

    def test_tiles_without_names_or_prices_are_layout(self):
        self.assertEqual(search_problem([{"name": "", "price": None}, {"name": "x", "price": None}])[1], "layout")

    def test_tiles_never_appearing_is_layout(self):
        error = Exception('Page.wait_for_selector: Timeout 15000ms exceeded. waiting for locator("[data-testid^=qa_product_]")')
        self.assertEqual(classify_exception(error), "layout")

    def test_network_error_is_not_layout(self):
        self.assertEqual(classify_exception(Exception("Page.goto: net::ERR_NAME_NOT_RESOLVED")), "failed")


class KnownAnswer(unittest.TestCase):
    """A search repair is accepted only if most pinned URLs come back and every search gives usable tiles."""

    def test_passes_at_the_threshold(self):
        found = [("a", "u1", True, True)] * 4 + [("b", "u2", False, True)]
        self.assertTrue(known_answer_result(found, 0.8)[0])

    def test_fails_below_the_threshold(self):
        found = [("a", "u1", True, True)] * 3 + [("b", "u2", False, True)] * 2
        self.assertFalse(known_answer_result(found, 0.8)[0])

    def test_fails_when_a_search_gives_no_usable_tiles(self):
        found = [("a", "u1", True, True)] * 9 + [("b", "u2", False, False)]
        self.assertFalse(known_answer_result(found, 0.8)[0])

    def test_fails_with_no_pins(self):
        self.assertFalse(known_answer_result([], 0.8)[0])


class RepairBudget(unittest.TestCase):
    """Repairs are expensive: each is logged, and a site gets at most MAX_PER_WINDOW per 7 days."""

    def row(self, site, day, outcome="accepted", minutes="12", tokens=""):
        return {"date": day, "site": site, "outcome": outcome, "minutes": minutes, "tokens": tokens}

    def test_budget_counts_only_this_site_inside_the_window(self):
        from datetime import date
        rows = [self.row("Segari", "2026-10-09"), self.row("Segari", "2026-10-01"), self.row("Astro", "2026-10-09")]
        self.assertEqual(budget_left(rows, "Segari", date(2026, 10, 9)), MAX_PER_WINDOW - 1)

    def test_budget_used_up(self):
        from datetime import date
        rows = [self.row("Segari", "2026-10-08"), self.row("Segari", "2026-10-09", "rolled_back")]
        self.assertEqual(budget_left(rows, "Segari", date(2026, 10, 9)), 0)

    def test_minutes_come_from_the_run_log(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "run_log.json").write_text('[{"t": 1000, "stage": "repair", "site": "Segari", "event": "start"}]')
            self.assertEqual(minutes_since_start(d, "Segari", now=1000 + 600), 10.0)
            self.assertIsNone(minutes_since_start(d, "Astro"))

    def test_summary_adds_up(self):
        rows = [self.row("Segari", "d", "accepted", "10", "50000"), self.row("Segari", "d", "rolled_back", "20", "")]
        self.assertEqual(summarize(rows)["Segari"], {"repairs": 2, "accepted": 1, "minutes": 30.0, "tokens": 50000})


class WeeklySelection(unittest.TestCase):
    """The mechanical checks around the weekly judgment step."""

    SPECS = {"ayam": "dada ayam beku, 500 g, not marinated", "cabe merah": "cabai merah keriting, fresh, 100 to 250 g",
             "telur": "telur ayam negeri, pack of 10 butir", "ikan": "ikan beku, an affordable type"}

    def test_spec_band(self):
        self.assertEqual(spec_band(self.SPECS["cabe merah"]), (100.0, 250.0, "weight"))
        self.assertEqual(spec_band(self.SPECS["ayam"]), (400.0, 600.0, "weight"))     # one size: +/- 20%
        self.assertEqual(spec_band(self.SPECS["telur"]), (8.0, 12.0, "count"))
        self.assertIsNone(spec_band(self.SPECS["ikan"]))

    def test_tile_fit(self):
        band = spec_band(self.SPECS["ayam"])
        self.assertTrue(tile_fit("450 - 500 gram / pack", band))
        self.assertFalse(tile_fit("1.2 - 1.3 kg / pack", band))                        # a whole chicken
        self.assertIsNone(tile_fit("4 Pcs, 6 Pcs +5 Lainnya", band))                  # several sizes: not judged

    def sel(self, **kw):
        row = {"company": "Segari", "keyword": "cabe merah", "role": "primary",
               "product_url": "https://segari.id/p/cabai-merah-keriting-100-gram", "chip_label": ""}
        row.update(kw)
        return row

    def test_valid_selection_has_no_errors(self):
        errors, _ = validate([self.sel()], self.SPECS, {})
        self.assertEqual(errors, [])

    def test_selection_errors(self):
        bad = [self.sel(product_url="https://segari.id/p/x?ref=1"), self.sel(role="main"),
               self.sel(company="Tokopedia"), self.sel(product_url="https://www.astronauts.id/p/x-1")]
        errors, _ = validate(bad, self.SPECS, {})
        self.assertTrue(any("query string" in e for e in errors))
        self.assertTrue(any("role must be" in e for e in errors))
        self.assertTrue(any("unknown company" in e for e in errors))
        self.assertTrue(any("not a Segari product page" in e for e in errors))

    def test_two_primaries_is_an_error(self):
        errors, _ = validate([self.sel(), self.sel(product_url="https://segari.id/p/other")], self.SPECS, {})
        self.assertTrue(any("more than one primary" in e for e in errors))

    def test_out_of_band_pick_is_a_warning(self):
        raw = {"Segari|cabe merah": {"tiles": [{"url": "https://segari.id/p/cabai-merah-keriting-100-gram",
                                                 "name": "Cabai Merah Keriting 1 kg", "pack_options": "1 kg / pack"}]}}
        errors, warnings = validate([self.sel()], self.SPECS, raw)
        self.assertEqual(errors, [])
        self.assertTrue(any("outside the spec band" in w for w in warnings))

    def test_family_pack_is_caught_without_a_size_band(self):
        """The 2026-10-09 case: a 1 kg Ekonomis dori against 250 g packs, with no size in the ikan spec."""
        pin = lambda site, role, v: {"company": site, "keyword": "ikan", "role": role, "pack_size_value": str(v), "pack_size_unit": "g"}
        proposed = [pin("Sayurbox", "primary", 250), pin("Segari", "primary", 250), pin("Astro", "primary", 250),
                    pin("Astro", "economy", 1000), pin("Astro", "backup", 500)]
        band = typical_band(proposed, "ikan")
        self.assertEqual(band, (125.0, 500.0, "weight"))
        self.assertFalse(size_fit(1000, 1000, "g", band))      # the family pack is flagged
        self.assertTrue(size_fit(500, 500, "g", band))         # a 500 g backup is not

    def test_changes_only_for_refreshed_pairs(self):
        old = [{"company": "Segari", "keyword": "telur", "role": "primary", "product_url": "u1", "chip_label": "", "sku_name": "A"},
               {"company": "Astro", "keyword": "telur", "role": "primary", "product_url": "u9", "chip_label": "", "sku_name": "Z"}]
        new = [{"company": "Segari", "keyword": "telur", "role": "primary", "product_url": "u2", "chip_label": "", "sku_name": "B"}]
        added, removed = changes(new, old)
        self.assertEqual([r["sku_name"] for r in added], ["B"])
        self.assertEqual([r["sku_name"] for r in removed], ["A"])                    # Astro is not refreshed: untouched


class WeeklyGate(unittest.TestCase):
    def test_unverified_location_stops_unless_accepted(self):
        status = {"Astro": {"failures": [{"type": "unverified", "keyword": "-", "detail": "x"}]}}
        with self.assertRaises(SystemExit) as stop:
            capture_gate(status, set())
        self.assertEqual(stop.exception.code, 3)
        capture_gate(status, {"Astro"})                                              # accepted: no stop

    def test_pack_options_are_read_once_per_page(self):
        cached = {"https://www.sayurbox.com/product/a": [], "https://www.sayurbox.com/product/b": []}
        urls = ["https://www.sayurbox.com/product/a", "https://www.sayurbox.com/product/c", "https://www.sayurbox.com/product/b"]
        self.assertEqual(pages_to_read(urls, cached), ["https://www.sayurbox.com/product/c"])

    def test_layout_failure_stops_for_a_repair(self):
        with self.assertRaises(SystemExit):
            capture_gate({"Segari": {"failures": [{"type": "layout", "keyword": "telur", "detail": "no tiles"}]}}, set())


class SayurboxPackOptions(unittest.TestCase):
    """Pack options are read from the chips' styling, and only on pages that can have several sizes."""

    def test_greyed_out_chip_is_unavailable(self):
        from sites.sayurbox import _chip_available
        grey = {"bg": "rgb(208, 208, 208)", "border": "rgb(208, 208, 208)", "fg": "rgb(51, 65, 85)"}
        selected = {"bg": "rgb(231, 243, 233)", "border": "rgb(17, 137, 37)", "fg": "rgb(17, 137, 37)"}
        plain = {"bg": "rgba(0, 0, 0, 0)", "border": "rgb(208, 208, 208)", "fg": "rgb(15, 23, 42)"}
        self.assertFalse(_chip_available(grey))
        self.assertTrue(_chip_available(selected))
        self.assertTrue(_chip_available(plain))

    def test_several_sizes(self):
        self.assertTrue(several_sizes("4 Pcs, 6 Pcs +5 Lainnya"))
        self.assertTrue(several_sizes("400-500 gram, +1 Lainnya"))
        self.assertFalse(several_sizes("500 gram"))
        self.assertFalse(several_sizes(None))

    def test_only_pages_with_several_sizes_are_opened(self):
        raw = {"Sayurbox|telur": {"tiles": [
            {"url": "https://s/p/multi", "pack_options": "4 Pcs, 6 Pcs +5 Lainnya"},
            {"url": "https://s/p/single", "pack_options": "10 pcs"}]}}
        tracked = [
            {"company": "Sayurbox", "product_url": "https://s/p/single", "chip_label": ""},          # one size: skipped
            {"company": "Sayurbox", "product_url": "https://s/p/gone", "chip_label": "150 g"},      # pinned to a chip: opened
            {"company": "Sayurbox", "product_url": "https://s/p/gone2", "chip_label": ""},          # not in results, no chip
            {"company": "Segari", "product_url": "https://seg/p/x", "chip_label": ""}]
        self.assertEqual(chip_candidates(raw, tracked), ["https://s/p/gone", "https://s/p/multi"])


class History(unittest.TestCase):
    """history.db is a copy of the run folders; the dashboard uses each day's latest complete run."""

    def make_run(self, root, name, sites=("Sayurbox", "Segari", "Astro"), price=10000, lead="**Lead.**", keyword="telur"):
        from lib.schema import EXTRACT_COLUMNS, write_csv
        run = Path(root) / name
        rows = [dict.fromkeys(EXTRACT_COLUMNS, "") | {"company": s, "keyword": keyword, "sku_name": f"{s} {keyword}", "pack_size_value": "10",
                "pack_size_unit": "pcs", "price_final": str(price if s == "Sayurbox" else 20000), "selected": "Y", "confidence": "high"}
                for s in sites]
        write_csv(run / "extracted_prices.csv", EXTRACT_COLUMNS, rows)
        (run / "report.md").write_text(f"# Competitor Price Benchmark: {name}\n\n{lead}\n\nRun date: x\n", encoding="utf-8")
        return run

    def test_load_rebuild_and_latest_complete_run_per_day(self):
        from lib import history
        from tools.build_dashboard import dashboard_data
        with tempfile.TemporaryDirectory() as d:
            self.make_run(d, "2026-10-02_2", price=12000)
            self.make_run(d, "2026-10-02_10", price=8000)                          # the day's last run (10 after 2)
            self.make_run(d, "2026-10-02_11", sites=("Sayurbox", "Segari"))        # not complete: ignored
            conn = history.connect(Path(d) / "h.db")
            self.assertEqual(history.rebuild(conn, d), (3, 0))
            days = dashboard_data(conn, {"telur": {"category": "Protein", "unit": "per butir", "spec": ""}}, "")["days"]
            self.assertEqual([x["run"] for x in days], ["2026-10-02_10"])
            self.assertEqual(days[0]["keywords"]["telur"]["index"], 40.0)          # 800 / 2000 per piece
            self.assertEqual(days[0]["unverified"], [])

    def test_a_later_partial_run_does_not_blank_other_keywords(self):
        from lib import history
        from tools.build_dashboard import dashboard_data
        kvi = {k: {"category": "Protein", "unit": "per butir", "spec": ""} for k in ("telur", "tempe")}
        with tempfile.TemporaryDirectory() as d:
            self.make_run(d, "2026-10-09_1", price=8000)                            # daily: telur
            self.make_run(d, "2026-10-09_2", keyword="tempe", lead="**Weekly.**")   # weekly, tempe only
            self.make_run(d, "2026-10-08_1", price=9000)                            # before `since`
            conn = history.connect(Path(d) / "h.db")
            history.rebuild(conn, d)
            days = dashboard_data(conn, kvi, "2026-10-09")["days"]
        self.assertEqual([x["date"] for x in days], ["2026-10-09"])
        self.assertEqual(days[0]["keywords"]["telur"]["index"], 40.0)
        self.assertEqual(days[0]["keywords"]["tempe"]["index"], 50.0)
        self.assertNotIn("lead", days[0])                               # the analyst note stays in report.md

    def test_dashboard_carries_the_last_13_months(self):
        from tools.build_dashboard import history_start
        self.assertEqual(history_start("2027-12-15"), "2026-12-01")
        self.assertEqual(history_start("2027-01-03"), "2026-01-01")
        self.assertEqual(history_start("2026-10-09", months=1), "2026-10-01")

    def test_unverified_delivery_location_reaches_the_dashboard(self):
        from lib import history
        from tools.build_dashboard import dashboard_data
        with tempfile.TemporaryDirectory() as d:
            run = self.make_run(d, "2026-10-09_1")
            (run / "capture_status.json").write_text(json.dumps({"Sayurbox": {"location_ok": True}, "Astro": {"location_ok": False, "location_text": "x"}}))
            conn = history.connect(Path(d) / "h.db")
            history.rebuild(conn, d)
            days = dashboard_data(conn, {"telur": {"category": "Protein", "unit": "per butir", "spec": ""}}, "")["days"]
        self.assertEqual(days[0]["unverified"], ["Astro"])

    def test_loading_a_run_twice_does_not_duplicate_it(self):
        from lib import history
        with tempfile.TemporaryDirectory() as d:
            run = self.make_run(d, "2026-10-09_4")
            conn = history.connect(Path(d) / "h.db")
            history.load_run(conn, run); history.load_run(conn, run)
            self.assertEqual(len(history.run_rows(conn, "2026-10-09_4")), 3)

    def test_a_missing_index_says_why(self):
        from tools.build_dashboard import coverage
        ours = {"site": "Sayurbox", "economy": False}; theirs = {"site": "Segari", "economy": False}
        theirs_eco = {"site": "Segari", "economy": True}
        self.assertEqual(coverage([ours, theirs], None, None), "ok")
        self.assertEqual(coverage([theirs], None, None), "gap")                       # they sell it, we have nothing comparable
        self.assertEqual(coverage([theirs], None, "out_of_stock: x"), "nodata")       # we sell it, could not read it
        self.assertEqual(coverage([ours], None, None), "nocomp")
        self.assertEqual(coverage([ours, theirs, theirs_eco], True, None), "gap")     # an economy gap
        self.assertEqual(coverage([], True, None), "none")

    def day(self, date, items=1, status="ok"):
        item = {"site": "Segari", "name": "Telur", "chip": "", "pack": "10 pcs", "url": "u", "economy": False, "price": 20000,
                "list": None, "gated": None, "gate": "", "unit": 2000.0, "backup": False, "confidence": "high"}
        return {"date": date, "keywords": {"telur": {"status": status, "items": [dict(item) for _ in range(items)]}}}

    def test_compact_keeps_recent_detail_and_each_periods_reading(self):
        from tools.build_dashboard import compact
        days = [self.day("2026-01-05"), self.day("2026-01-06"), self.day("2026-06-01"), self.day("2026-06-02")]
        data = compact({"days": days}, detail_days=30)
        kept = [d["date"] for d in data["days"] if d["detail"]]
        self.assertEqual(kept, ["2026-01-06", "2026-06-01", "2026-06-02"])   # 6 Jan closes its week and month; June is recent
        self.assertEqual(len(data["catalog"]), 1)                           # one item, stored once
        self.assertEqual(data["days"][0]["keywords"]["telur"]["sig"], data["days"][1]["keywords"]["telur"]["sig"])

    def test_a_partial_run_does_not_close_the_period(self):
        from tools.build_dashboard import kept_detail
        days = [self.day("2026-01-05"), self.day("2026-01-06", items=0, status="none")]
        self.assertIn(("2026-01-05", "telur"), kept_detail(days, detail_days=0))

    def test_page_has_its_title_in_the_head(self):
        from tools.build_dashboard import render
        page = render({"kvi": {}, "days": [], "early_before": "", "built_at": "now", "catalog": [], "gates": [], "notes": []})
        self.assertIn("<title>", page.split("</head>")[0])
        self.assertNotIn("__DATA__", page)


if __name__ == "__main__":
    unittest.main()


class KviList(unittest.TestCase):
    """The KVI list is read by column name; the KVI id keys everything, the search term is only what is typed."""

    def write(self, d, text):
        path = Path(d) / "kvi_list.md"
        path.write_text(text, encoding="utf-8")
        return path

    def test_new_layout(self):
        from lib.kvi import read_kvi_list
        with tempfile.TemporaryDirectory() as d:
            kvi = read_kvi_list(self.write(d, "Notes | not a table\n\n| KVI | Department | CDT group | Search term | Unit | Comparable spec |\n"
                                              "|---|---|---|---|---|---|\n| ayam | Protein | Ayam potong | dada ayam boneless | per 100 g | 500 g |\n"))
        self.assertEqual(list(kvi), ["ayam"])
        self.assertEqual(kvi["ayam"], {"department": "Protein", "group": "Ayam potong", "search": "dada ayam boneless",
                                       "unit": "per 100 g", "spec": "500 g"})

    def test_old_layout_still_reads(self):
        from lib.kvi import read_kvi_list
        with tempfile.TemporaryDirectory() as d:
            kvi = read_kvi_list(self.write(d, "| Keyword | Category | Preferred unit | Comparable spec hint (optional) |\n|---|---|---|---|\n"
                                              "| telur | Protein | per butir | 10 butir |\n"))
        self.assertEqual(kvi["telur"], {"department": "Protein", "group": "Protein", "search": "telur", "unit": "per butir", "spec": "10 butir"})

    def test_the_real_list(self):
        from lib.kvi import read_kvi_list
        from lib.kvi import current_id
        kvi = read_kvi_list()
        for old in ("telur", "ayam", "ikan", "bawang merah", "bawang putih", "cabe merah", "cabe rawit", "beras"):
            self.assertIn(current_id(old), kvi)                                 # ids in the price history still lead somewhere
        self.assertTrue(all(v["search"] and v["department"] and v["group"] for v in kvi.values()))
        self.assertTrue(all(spec_band(v["spec"]) or "butir" in v["spec"] for v in kvi.values()))
        from tools.build_dashboard import kvi_table
        self.assertEqual(kvi_table()["dada ayam"]["group"], "Ayam potong")

    def test_renamed_kvis(self):
        from lib.kvi import renamed_kvis
        with tempfile.TemporaryDirectory() as d:
            path = self.write(d, "| KVI |\n|---|\n| dada ayam |\n\n## Renamed KVIs\nNote.\n\n- ayam → dada ayam\n- ikan -> ikan dori\n")
            self.assertEqual(renamed_kvis(path), {"ayam": "dada ayam", "ikan": "ikan dori"})

    def test_pins_use_current_ids(self):
        import csv
        from lib.kvi import read_kvi_list
        from lib.schema import TRACKED_SKUS
        stale = {r["keyword"] for r in csv.DictReader(open(TRACKED_SKUS, encoding="utf-8"))} - set(read_kvi_list())
        self.assertEqual(stale, set(), "tracked_skus.csv has keywords that are not KVI ids (renamed?)")


class SizeOfTheKviUnit(unittest.TestCase):
    """A name or URL stating a count and a weight is read in the KVI's own unit."""

    def test_parse_prefers_the_unit_class(self):
        from lib.pricelib import parse_size_range
        self.assertEqual(parse_size_range("Azaki Tahu Putih Isi 9 Pcs 450 gram", "weight"), (450.0, 450.0, "gram"))
        self.assertEqual(parse_size_range("Azaki Tahu Putih Isi 9 Pcs 450 gram"), (9.0, 9.0, "pcs"))
        self.assertEqual(parse_size_range("8 pcs 450 - 500 gram", "weight"), (450.0, 500.0, "gram"))
        self.assertEqual(parse_size_range("Telur 10 butir 600 g", "count"), (10.0, 10.0, "butir"))

    def test_pin_size_falls_through_to_the_url(self):
        from pipeline.weekly_capture import pin_size
        url = "https://www.astronauts.id/p/kims-tahu-kuning-10-pcs-500gram-3741"
        self.assertEqual(pin_size({"name": "Kim's Tahu Kuning 10 pcs"}, url, "", "weight"), (500.0, "gram"))
        self.assertEqual(pin_size({"name": "Kim's Tahu Kuning 10 pcs"}, url, "", None), (10.0, "pcs"))
        self.assertEqual(pin_size({"name": "Ikan Kembung"}, "https://x/ikan-q", "350 - 450 g", "weight"), (400.0, "g"))

    def test_daily_check_ignores_a_count_against_a_weight_pin(self):
        state = verify_size({"pack_size_value": "500", "pack_size_unit": "g"}, {"pack_size_text": "500gram"}, "Kim's Tahu 10 pcs", "")
        self.assertEqual(state[0], "ok")
        state = verify_size({"pack_size_value": "500", "pack_size_unit": "g"}, {}, "Kim's Tahu 10 pcs", "")
        self.assertEqual(state[0], "unknown")                                   # no weight anywhere: unverified, not wrong
        state = verify_size({"pack_size_value": "500", "pack_size_unit": "g"}, {"pack_size_text": "250 gram"}, "Tahu 10 pcs", "")
        self.assertEqual(state[0], "mismatch")                                  # a different weight is still a mismatch


class WeeklyReads(unittest.TestCase):
    """A re-run of the read step reads only the picks that changed, within the same run and the hour."""
    def pick(self, keyword, role="primary", url="https://www.sayurbox.com/product/x", chip=""):
        return {"company": "Sayurbox", "keyword": keyword, "role": role, "product_url": url, "chip_label": chip}

    def test_only_changed_picks_are_read_again(self):
        first = [self.pick("telur"), self.pick("tomat", chip="250 gram")]
        cache = remember_reads({}, list(enumerate(first)), [{"index": 0, "row": {"a": 1}, "pin": {"b": 2}},
                                                          {"index": 1, "problem": "out of stock"}], now=1000)
        second = [self.pick("telur"), self.pick("tomat", chip="500 g")]
        reused, to_read = split_reads(second, cache, now=1600)
        self.assertEqual(reused, [{"index": 0, "row": {"a": 1}, "pin": {"b": 2}}])
        self.assertEqual([i for i, _ in to_read], [1])

    def test_a_reading_expires_after_the_hour(self):
        picks = [self.pick("telur")]
        cache = remember_reads({}, list(enumerate(picks)), [{"index": 0, "row": {}, "pin": {}}], now=0)
        reused, to_read = split_reads(picks, cache, now=3601)
        self.assertEqual((reused, len(to_read)), ([], 1))
        self.assertEqual(remember_reads(cache, [], [], now=3601), {})

    def test_a_page_that_could_not_be_read_is_tried_again(self):
        picks = [self.pick("timun", chip="500 g")]
        cache = remember_reads({}, list(enumerate(picks)), [{"index": 0, "unread": True, "problem": "x"}], now=0)
        self.assertEqual(split_reads(picks, cache, now=10)[1], [(0, picks[0])])

    def test_the_same_page_in_another_role_is_its_own_reading(self):
        cache = remember_reads({}, [(0, self.pick("apel"))], [{"index": 0, "row": {}, "pin": {}}], now=0)
        self.assertEqual(len(split_reads([self.pick("apel", role="backup")], cache, now=1)[1]), 1)

    def test_a_pack_size_that_would_not_select_shows_as_not_available(self):
        chips = {"u": [{"label": "500 gr - Ekonomis", "selectable": True}, {"label": "250 g", "selectable": True}]}
        got = mark_unselectable(chips, [["u", "500 gr Ekonomis"]])
        self.assertEqual([c["selectable"] for c in got["u"]], [False, True])
