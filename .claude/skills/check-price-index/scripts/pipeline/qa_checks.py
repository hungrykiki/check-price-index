#!/usr/bin/env python3
"""Deterministic quality checks on a daily run. No model involved.

Reads <run>/extracted_prices.csv, <run>/collect_status.json and knowledge/config/tracked_skus.csv,
and writes <run>/qa_report.json. Exit code: 0 pass, 1 partial, 2 fail.

Per-site failure types, and what to do next:
  build   no extractor exists for the site yet: call the site-extractor agent in BUILD mode
  layout  the page layout probably changed: call the site-extractor agent in REPAIR mode
  blocked login prompt, CAPTCHA, block or wrong location: stop and tell the user
  unverified  the delivery location could not be read, or it changed since the last accepted reading: stop,
              show the user the old and new text, and ask whether the address is right; if it is, re-run with
              --accept-location <Company> (the new reading is then the one later runs compare with)
  drift   prices moved a lot against each SKU's own baseline (median of its last 3 runs): human review
Single pairs that fail (delisted, mismatched, out of stock, suspect price) are listed in
fallback_pairs and handled by the model flow (backup, then search, then "needs refresh").

Usage: python3 scripts/pipeline/qa_checks.py <run> [--sites Segari Sayurbox] [--keywords telur]
"""
import argparse
import json
import re
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib.kvi import current_id
from lib.location import describe, mark_accepted
from lib.schema import TRACKED_SKUS, read_csv, run_file, save

PRICE_MIN, PRICE_MAX = 500, 500_000        # IDR; a price outside this range is a misread
DRIFT_ROW, DRIFT_MEDIAN = 0.40, 0.40       # one SKU / a site's median moved by more than this vs baseline
SITE_LAYOUT_SHARE, SITE_DISAGREE_SHARE = 0.30, 0.20
BASELINE_RUNS = 3                          # a SKU's baseline is the median of its last N earlier prices
FAILURE_RANK = {"blocked": 3, "unverified": 3, "build": 2, "layout": 2, "drift": 1, None: 0}


def num(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def is_economy(row):
    return (row.get("subvariant") or "").strip().lower() == "economy"


def sku_key(row):
    """One SKU: its product URL and chip. Pack sizes of one product can share a name ("Cabe Merah Keriting Astro
    Farm" in 100 g and 150 g) but never a URL, and pack options (chips) of one URL are different SKUs. Rows without
    a URL fall back to the name."""
    return (row["company"], current_id(row["keyword"]), (row.get("capture_ref") or "").strip() or row["sku_name"],
            row.get("chip_label") or "")


def selected_rows(path):
    return [r for r in read_csv(path) if (r.get("selected") or "").upper() == "Y"]


def run_key(path):
    m = re.fullmatch(r"(\d{4}-\d{2}-\d{2})_(\d+)", path.name)
    return (m.group(1), int(m.group(2))) if m else None


def sku_baseline(run_dir):
    """{(company, keyword, sku_name, chip_label): (median price, [run names])} from earlier runs.

    Uses the last BASELINE_RUNS selected, non-low-confidence prices of that SKU, one per run, so a
    test run, a partial run or a single bad read cannot become the reference on its own."""
    me = run_key(run_dir)
    if not me:
        return {}
    earlier = sorted(((run_key(p), p) for p in run_dir.parent.iterdir()
                      if p.is_dir() and run_key(p) and run_key(p) < me and (run_file(p, "extracted_prices.csv")).exists()),
                     key=lambda pair: pair[0], reverse=True)         # newest first
    prices = {}
    for _, path in earlier:
        for r in selected_rows(run_file(path, "extracted_prices.csv")):
            price, key = num(r.get("price_final")), sku_key(r)
            history = prices.setdefault(key, [])
            if price and (r.get("confidence") or "").lower() != "low" and len(history) < BASELINE_RUNS \
                    and path.name not in [name for _, name in history]:
                history.append((price, path.name))
    return {k: (statistics.median(p for p, _ in h), [n for _, n in h]) for k, h in prices.items() if h}


class Report:
    """Collects per-site failures, failing pairs and warnings."""

    def __init__(self, companies):
        self.sites = {c: {"status": "pass", "failure_type": None, "reasons": []} for c in companies}
        self.fallback, self.warnings = [], []

    def fail(self, site, failure_type, reason):
        entry = self.sites[site]
        entry["status"] = "fail"
        if FAILURE_RANK[failure_type] > FAILURE_RANK[entry["failure_type"]]:
            entry["failure_type"] = failure_type
        entry["reasons"].append(reason)

    def overall(self):
        if any(s["status"] == "fail" for s in self.sites.values()):
            return "fail"
        return "partial" if self.fallback else "pass"


def check_collector_status(report, status, pairs, accepted=()):
    """Blocked / location / layout / selector-disagreement problems reported by the collector."""
    attempted = {c: sum(1 for p in pairs if p[0] == c) for c in report.sites}
    for company, info in status.get("sites", {}).items():
        if company not in report.sites:
            continue
        if info.get("location_ok") is None:          # prices depend on the address: never assume it
            if company in accepted:
                report.warnings.append(f"{company}: {describe(info)}; accepted by the user")
            else:
                report.fail(company, "unverified", describe(info))
        if info.get("location_ok") is False:
            report.fail(company, "blocked", describe(info))
        if info.get("disagreements") and info.get("ok") and info["disagreements"] / info["ok"] >= SITE_DISAGREE_SHARE:
            report.fail(company, "layout", f"price selector and JSON-LD disagree on {info['disagreements'] / info['ok']:.0%} of rows")
    for w in status.get("warnings", []):
        report.warnings.append(f"{w['company']} / {w['keyword']}: {w['detail']}")
    failures_by_site = {}
    for f in status.get("failures", []):
        company = f["company"]
        if company not in report.sites:
            continue
        failures_by_site.setdefault(company, []).append(f)
        if f["type"] == "blocked":
            report.fail(company, "blocked", f"{f['keyword']}: {f['detail']}")
        elif f["type"] == "no_extractor":
            if not any("no extractor" in r for r in report.sites[company]["reasons"]):
                report.fail(company, "build", f"no extractor yet ({f['detail']})")
        else:
            report.fallback.append([company, f["keyword"], f"{f['type']}: {f['detail']}"])
    for company, failures in failures_by_site.items():
        layout = [f for f in failures if f["type"] == "layout"]
        if layout and len(layout) / max(attempted[company], 1) >= SITE_LAYOUT_SHARE:
            report.fail(company, "layout", f"{len(layout)} of {attempted[company]} pages could not be read")


def check_rows(report, rows, pairs):
    """Every pinned pair has a (non-economy) row, and every row has a plausible price and pack size."""
    covered = {(r["company"], r["keyword"]) for r in rows if not is_economy(r)}
    for pair in sorted(pairs):
        already = any(f[0] == pair[0] and f[1] == pair[1] for f in report.fallback)
        if pair not in covered and not already and report.sites[pair[0]]["failure_type"] != "blocked":
            report.fallback.append([pair[0], pair[1], "no row collected"])
    for r in rows:
        pair, price = (r["company"], r["keyword"]), num(r.get("price_final"))
        if price is None or not num(r.get("pack_size_value")):
            report.fallback.append([*pair, "missing price or pack size"])
        elif not PRICE_MIN <= price <= PRICE_MAX:
            report.fallback.append([*pair, f"price {price:g} outside {PRICE_MIN}-{PRICE_MAX}"])


def check_drift(report, run_dir, rows):
    """Each SKU against its own baseline."""
    baseline = sku_baseline(run_dir)
    if not baseline:
        report.warnings.append("no earlier prices for these SKUs; drift check skipped")
        return
    changes = {}
    for r in rows:
        ref, now = baseline.get(sku_key(r)), num(r.get("price_final"))
        if not (ref and now):
            continue
        before, names = ref
        change = abs(now - before) / before
        changes.setdefault(r["company"], []).append(change)
        if change > DRIFT_ROW:
            report.fallback.append([r["company"], r["keyword"], f"price moved {change:.0%} vs baseline {before:g} "
                                                      f"(median of {', '.join(names)}); re-read once"])
    for company, values in changes.items():
        if len(values) >= 5 and statistics.median(values) > DRIFT_MEDIAN:
            report.fail(company, "drift", f"median price change {statistics.median(values):.0%} vs baseline")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run_dir")
    ap.add_argument("--tracked", default=str(TRACKED_SKUS))
    ap.add_argument("--sites", nargs="*", default=None)
    ap.add_argument("--keywords", nargs="*", default=None, help="only these keywords (match the collector run)")
    ap.add_argument("--accept-location", nargs="*", default=[], metavar="COMPANY",
                    help="the user confirmed these sites' address is right although it was not verified or changed")
    args = ap.parse_args()
    run_dir = Path(args.run_dir)

    tracked = read_csv(args.tracked)
    if args.sites:
        tracked = [r for r in tracked if r["company"] in args.sites]
    if args.keywords:
        wanted = {k.strip().lower() for k in args.keywords}
        tracked = [r for r in tracked if r["keyword"].strip().lower() in wanted]
    pairs = {(r["company"], r["keyword"]) for r in tracked}
    status = json.loads((run_file(run_dir, "collect_status.json")).read_text(encoding="utf-8"))
    rows = selected_rows(run_file(run_dir, "extracted_prices.csv"))

    report = Report(sorted({c for c, _ in pairs}))
    check_collector_status(report, status, pairs, set(args.accept_location))
    mark_accepted(run_dir, [c for c in args.accept_location if c in report.sites])   # later runs compare with it
    check_rows(report, rows, pairs)
    check_drift(report, run_dir, rows)

    overall = report.overall()
    save(run_file(run_dir, "qa_report.json"), json.dumps(
        {"status": overall, "run": run_dir.name, "sites": report.sites,
         "fallback_pairs": report.fallback, "warnings": report.warnings}, indent=2), encoding="utf-8")
    print(f"QA {overall.upper()} for {run_dir.name}")
    for company, site in report.sites.items():
        if site["status"] != "pass":
            print(f"  {company}: {site['failure_type']} - {'; '.join(site['reasons'])}")
    print(f"  {len(report.fallback)} pair(s) need the model fallback" if report.fallback else "  no fallback pairs")
    sys.exit({"pass": 0, "partial": 1, "fail": 2}[overall])


if __name__ == "__main__":
    main()
