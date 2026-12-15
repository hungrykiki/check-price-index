#!/usr/bin/env python3
"""Daily collector: read every pinned SKU from its product page. No model involved.

How a page is read is defined per site in scripts/sites/<site>.py (contract: sites/_template.py).
For each (company, keyword) it tries the primary pin, then the backups, in the user's Chrome
(started with remote debugging, see docs/OPERATING.md). It writes <run>/extracted_prices.csv and
<run>/collect_status.json.

It never logs in, enters addresses or solves CAPTCHAs. A block, login prompt or wrong location is
reported as type "blocked" and left for a human. The delivery location is checked as lib/location.py says:
against a label if one is set, else against the last accepted reading in an earlier run.

Usage:
  python3 scripts/pipeline/collect_pinned.py <run> [--sites Segari Sayurbox] [--keywords telur "cabe merah"]
                                                   [--expect "Segari=<a part of your address label>"] [--delay 0.6]
"""
import argparse
import json
import random
import sys
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib.browser import chrome, new_page
from lib.config import ConfigError, expected_locations
from lib.extractors import load_extractor, read_site_location, slug
from lib.location import assess, last_location, print_first_time
from lib.pricelib import name_score, norm_chip, parse_size_range, size_class, size_in_range
from lib.runlog import stage
from lib.schema import DEFAULT_CDP, EXTRACT_COLUMNS, TRACKED_SKUS, read_csv, write_csv, run_file, save

NAME_THRESHOLD = 0.75                  # minimum similarity between the pinned and the page product name
BLOCK_MARKERS = ["captcha", "verify you are human", "are you a robot"]
BUNDLE_MARKERS = ("bundle", "buy ", " + ", "paket")     # a bundle chip's size text is not the pack size


# ---------------------------------------------------------------- pins
def load_pins(path, sites=None, keywords=None):
    """{(company, keyword): [pins]} with the primary first, then the backups in file order."""
    groups = OrderedDict()
    for r in read_csv(path):
        if sites and r["company"] not in sites:
            continue
        if keywords and r["keyword"].strip().lower() not in keywords:
            continue
        groups.setdefault((r["company"], r["keyword"]), []).append(r)
    for rows in groups.values():
        rows.sort(key=lambda r: r["role"] != "primary")
    return groups


def split_roles(pins):
    """(primary and backups in fallback order, economy pins). Economy items are not fallbacks:
    they are always collected and compete in the index (see knowledge/rules/selection_rules.md)."""
    return [p for p in pins if p["role"] != "economy"], [p for p in pins if p["role"] == "economy"]


def verify_size(pin, data, name, chip):
    """Check the pinned pack size against what the page itself says.

    Evidence, in order: the page's pack-size text (Segari "450 - 500 gram / pack"), the selected chip
    (Sayurbox "150 g"), a size in the product name. "Nett ..." fragments are ignored (frozen items:
    nett is the defrosted weight, the communicated size is the frozen weight).
    Returns (state, source, detail); state is "ok", "mismatch" or "unknown".
    """
    if not pin.get("pack_size_value"):
        return "unknown", None, "no pinned pack size"
    value, unit = float(pin["pack_size_value"]), pin["pack_size_unit"]
    chip_text = None if any(b in (chip or "").lower() for b in BUNDLE_MARKERS) else chip
    found = [(source, size) for source, text in (("page", data.get("pack_size_text")), ("chip", chip_text), ("name", name))
             for size in [parse_size_range(text, size_class(unit))] if size]
    if not found:
        return "unknown", None, "page does not state a pack size"
    # only evidence in the pin's own unit class counts: "1 pack" or "10 pcs" says nothing against a 100 g pin
    same = [f for f in found if size_class(f[1][2]) == size_class(unit)]
    if not same:
        return "unknown", None, f"page states only {found[0][1][0]:g} {found[0][1][2]}, not a {size_class(unit)}"
    source, (low, high, page_unit) = same[0]
    shown = f"{low:g}" if low == high else f"{low:g}-{high:g}"
    ok = size_in_range(value, unit, low, high, page_unit)
    return ("ok" if ok else "mismatch"), source, f"{source} says {shown} {page_unit}, pin says {value:g} {unit}"


# ---------------------------------------------------------------- reading one page
def open_page(page, url, settle_ms=1500):
    """Load a product page, retrying once (a slow page often loads the second time).
    settle_ms is a fixed wait after load; an extractor can lower it with SETTLE_MS if it waits for the page itself.

    Returns (response, None) on success or (None, error) if both attempts failed."""
    error = None
    for attempt in (1, 2):
        try:
            response = page.goto(url, wait_until="domcontentloaded", timeout=30000 if attempt == 1 else 45000)
            page.wait_for_timeout(settle_ms)
            return response, None
        except Exception as e:
            error = e
            page.wait_for_timeout(2000)
    return None, error


def block_marker(page, ext):
    """The first CAPTCHA / bot-check marker found in the page text, or None."""
    try:
        body = page.inner_text("body").lower()
    except Exception:
        return None
    markers = BLOCK_MARKERS + list(getattr(ext, "BLOCKED_TEXT", []) or [])
    return next((m for m in markers if m.lower() in body), None)


def extract_with_retry(page, ext):
    """Run the extractor, retrying once if name or price came back empty (client-rendered pages)."""
    data = {}
    for attempt in (1, 2):
        try:
            data = ext.extract(page)
            if (data.get("name") or "").strip() and data.get("price_final") is not None:
                return data
        except Exception:
            if attempt == 2:
                raise
        page.wait_for_timeout(3000)
    return data


def split_gated_price(data, notes):
    """Return (price_final, gated_price).

    A promo that needs a minimum basket is not the everyday price: the displayed price goes to
    gated_price and the list price becomes price_final, so the plain index stays everyday vs
    everyday while the gated index shows the promo as a shopper sees it."""
    price, list_price = data["price_final"], data.get("price_list")
    if not data.get("gate_min_spend"):
        return price, ""
    if list_price and list_price > price:
        return list_price, price
    notes.append("spend-gated price but no list price to use as everyday price")
    return price, ""


def read_pin(page, pin, ext):
    """Read one pinned product page. Returns {"status": "ok", ...} or {"status": <failure type>, "detail": ...}."""
    response, error = open_page(page, pin["product_url"], getattr(ext, "SETTLE_MS", 1500))
    if error is not None:
        return {"status": "http_error", "detail": f"load failed twice: {str(error)[:100]}"}
    if response is not None and response.status in (401, 403, 429):
        return {"status": "blocked", "detail": f"HTTP {response.status}"}
    if response is not None and response.status >= 400:
        return {"status": "http_error", "detail": f"HTTP {response.status}"}
    marker = block_marker(page, ext)
    if marker:
        return {"status": "blocked", "detail": f"page contains '{marker}'"}

    wanted_chip = (pin.get("chip_label") or "").strip()      # a chip is a selectable size or flavour
    if wanted_chip and hasattr(ext, "select_chip"):
        try:
            ext.select_chip(page, wanted_chip)
        except Exception:
            pass
    try:
        data = extract_with_retry(page, ext)
    except Exception as e:
        return {"status": "layout", "detail": f"extractor raised {type(e).__name__}: {str(e)[:100]}"}
    name = (data.get("name") or "").strip()
    if data.get("price_final") is None or not name:
        return {"status": "layout", "detail": "extractor could not read name and price"}

    notes = []
    chip = (data.get("chip_label") or "").strip()
    chip_ok = norm_chip(chip) == norm_chip(wanted_chip) if wanted_chip else True
    if chip and not wanted_chip:
        notes.append(f"page has chips (selected '{chip}') but the pin has no chip_label")
    score = name_score(pin["sku_name"], name)
    size_state, size_source, size_detail = verify_size(pin, data, name, chip)
    if score < NAME_THRESHOLD or not chip_ok or size_state == "mismatch":
        return {"status": "mismatch",
                "detail": f"page '{name[:60]}' vs pinned '{pin['sku_name'][:60]}' "
                          f"(name score {score:.2f}; chip wanted '{wanted_chip}' got '{chip}'; {size_detail})"}
    if data.get("out_of_stock"):
        return {"status": "out_of_stock", "detail": "page shows out of stock"}

    notes.append(f"pack size verified from {size_source}: {size_detail}" if size_state == "ok"
                 else f"pack size not verifiable from page ({size_detail})")
    if name.lower() != pin["sku_name"].strip().lower():
        notes.append(f"page name '{name[:60]}'")
    check = data.get("price_check")
    disagreement = check is not None and abs(check - data["price_final"]) > 1
    if disagreement:
        notes.append(f"extractor disagreement: price {data['price_final']} vs check {check}")
    price_final, gated_price = split_gated_price(data, notes)
    if gated_price != "":
        notes.append(f"gated promo Rp{gated_price:g} ({data.get('gate_text')}); price_final is the everyday list price")
    return {"status": "ok", "name": name, "chip_label": chip, "price_final": price_final,
            "price_list": data.get("price_list"), "gated_price": gated_price,
            "gate_condition": data.get("gate_text") or "", "gate_min_spend": data.get("gate_min_spend") or "",
            "pack_size_text": data.get("pack_size_text") or "", "disagreement": disagreement,
            "size_verified": size_state == "ok", "notes": notes}


# ---------------------------------------------------------------- one (company, keyword)
def confidence_of(result, role):
    """high: size verified from the page. medium: a backup, or the page states no size.
    low: the two price reads disagree, or a backup whose size could not be verified.
    The economy role is judged like the primary."""
    if result["disagreement"] or (role == "backup" and not result["size_verified"]):
        return "low"
    return "medium" if role == "backup" or not result["size_verified"] else "high"


def to_row(pin, result, company, keyword, today, skipped=()):
    gated = result["gated_price"] != ""
    notes = ["daily pinned", "source: scraper"] + result["notes"]
    if pin["role"] == "backup":
        notes.append("backup used (" + "; ".join(skipped) + ")" if skipped else "backup used")
    row = dict.fromkeys(EXTRACT_COLUMNS, "")
    row.update(
        run_date=today, company=company, keyword=keyword, sponsored="N", sku_name=pin["sku_name"],
        chip_label=result["chip_label"], pack_size_value=pin["pack_size_value"], pack_size_unit=pin["pack_size_unit"],
        pack_size_raw=result["pack_size_text"] or f"{pin['pack_size_value']} {pin['pack_size_unit']}",
        price_list=result["price_list"] or "", price_final=result["price_final"], in_stock="Y",
        promo_flag="Y" if gated or (result["price_list"] and result["price_list"] > result["price_final"]) else "N",
        promo_type="Gated (min spend)" if gated else "", gate_condition=result["gate_condition"],
        gate_min_spend=result["gate_min_spend"], gated_price=result["gated_price"],
        subvariant="economy" if pin["role"] == "economy" else "",
        capture_ref=pin["product_url"], selected="Y", selection_reason=f"pinned {pin['role']}",
        confidence=confidence_of(result, pin["role"]), notes="; ".join(notes), source="scraper")
    return row


def collect_pair(page, ext, company, keyword, pins, delay, today):
    """Try the primary, then the backups. Returns (row or None, last failure or None, disagreement)."""
    last = {"status": "no_url", "detail": "no product_url pinned"}
    skipped = []                                     # why the pins before the one used were not
    for pin in pins:
        if not pin.get("product_url"):
            last = {"status": "no_url", "detail": f"{pin['role']} has no product_url"}
            skipped.append(f"{pin['role']}: no url")
            continue
        time.sleep(max(0.0, random.uniform(0.5, 1.5) * delay))
        result = read_pin(page, pin, ext)
        if result["status"] == "ok":
            return to_row(pin, result, company, keyword, today, skipped), None, result["disagreement"]
        last = result
        skipped.append(f"{pin['role']}: {result['status']}")
        if result["status"] == "blocked":
            break
    return None, last, False


# ---------------------------------------------------------------- one site
def collect_site(cdp, company, site_groups, label, previous, delay, today):
    """Collect every keyword of one site in its own browser tab. Returns that site's rows, failures,
    warnings, stats and location check; it touches no state shared with other sites."""
    rows, failures, warnings, location = [], [], [], None
    site = {"ok": 0, "failed": 0, "disagreements": 0, "seconds": 0.0}
    ext = load_extractor(company)
    if ext is None:
        for keyword in site_groups:
            site["failed"] += 1
            failures.append({"company": company, "keyword": keyword, "type": "no_extractor",
                             "detail": f"scripts/sites/{slug(company)}.py does not exist yet"})
        return {"company": company, "rows": rows, "failures": failures, "warnings": warnings,
                "site": site, "location": location}
    blocked = False
    with chrome(cdp) as browser:
        page = new_page(browser)
        try:
            for keyword, pins in site_groups.items():
                if blocked:
                    break
                started = time.time()
                if location is None:                 # once per site, on a page that shows the address
                    location = assess(read_site_location(page, ext)["text"], label, previous)
                    if location["ok"] is False:
                        blocked = True
                        site["failed"] += 1
                        failures.append({"company": company, "keyword": "-", "type": "blocked",
                                         "detail": f"location mismatch: '{location['text']}'"})
                        continue
                chain, economy = split_roles(pins)
                row, failure, disagreement = collect_pair(page, ext, company, keyword, chain, delay, today)
                if row:
                    rows.append(row)
                    site["ok"] += 1
                    site["disagreements"] += int(disagreement)
                else:
                    blocked = failure["status"] == "blocked"
                    site["failed"] += 1
                    failures.append({"company": company, "keyword": keyword, "type": failure["status"],
                                     "detail": failure["detail"]})
                for pin in economy:                  # an economy pin has no backup: a failure is only a warning
                    erow, efailure, _ = collect_pair(page, ext, company, keyword, [pin], delay, today)
                    if erow:
                        rows.append(erow)
                    else:
                        warnings.append({"company": company, "keyword": keyword,
                                         "detail": f"economy item not collected: {efailure['status']} ({efailure['detail']})"})
                site["seconds"] += time.time() - started
        finally:
            page.close()
    return {"company": company, "rows": rows, "failures": failures, "warnings": warnings,
            "site": site, "location": location}


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run_dir")
    ap.add_argument("--sites", nargs="*", default=None)
    ap.add_argument("--keywords", nargs="*", default=None, help="only these keywords (default: all pinned)")
    ap.add_argument("--tracked", default=str(TRACKED_SKUS))
    ap.add_argument("--cdp", default=DEFAULT_CDP)
    ap.add_argument("--expect", nargs="*", default=[], metavar="COMPANY=TEXT",
                    help="an expected location label for this run, over knowledge/config/local_settings.json")
    ap.add_argument("--delay", type=float, default=0.6, help="average seconds between page loads")
    args = ap.parse_args()

    run_dir = Path(args.run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)
    wanted = {k.strip().lower() for k in args.keywords} if args.keywords else None
    groups = load_pins(args.tracked, args.sites, wanted)
    for missing in sorted((wanted or set()) - {k.lower() for _, k in groups}):
        print(f"No pinned SKUs for keyword '{missing}'. Run it in weekly mode to pin it.")
    if not groups:
        sys.exit("No tracked SKUs found for the requested sites and keywords.")
    try:
        labels = expected_locations()
    except ConfigError as e:
        sys.exit(str(e))
    labels.update({c.strip().lower(): v.strip().lower() for c, _, v in (e.partition("=") for e in args.expect)})

    by_site = OrderedDict()                          # company -> {keyword: pins}, in pin-file order
    for (company, keyword), pins in groups.items():
        by_site.setdefault(company, OrderedDict())[keyword] = pins
    today = date.today().isoformat()
    with stage(run_dir, "collect", "-", "script"):
        # One thread per site, each with its own Playwright connection and tab (the sync API is not
        # thread-safe). Sites share no state; results are merged below in pin-file order.
        with ThreadPoolExecutor(max_workers=len(by_site)) as pool:
            futures = [pool.submit(collect_site, args.cdp, company, site_groups, labels.get(company.lower()),
                                   last_location(company, run_dir.parent, run_dir.name), args.delay, today)
                       for company, site_groups in by_site.items()]
            results = [f.result() for f in futures]

    rows, failures, warnings, per_site, locations = [], [], [], {}, {}
    for res in results:
        rows += res["rows"]
        failures += res["failures"]
        warnings += res["warnings"]
        per_site[res["company"]] = res["site"]
        if res["location"] is not None:
            locations[res["company"]] = res["location"]

    out = run_file(run_dir, "extracted_prices.csv")
    write_csv(out, EXTRACT_COLUMNS, read_csv(out) + rows)
    for company, location in locations.items():
        per_site[company].update(location_text=location["text"], location_ok=location["ok"],
                                 location_state=location["state"], location_previous=location["previous"])
    status = {"run_date": today, "rows": len(rows), "sites": per_site, "failures": failures, "warnings": warnings}
    save(run_file(run_dir, "collect_status.json"), json.dumps(status, indent=2), encoding="utf-8")
    print(f"collected {len(rows)} rows, {len(failures)} failures -> {run_dir}")
    for f in failures:
        print(f"  FAIL {f['company']} / {f['keyword']}: {f['type']} ({f['detail']})")
    for w in warnings:
        print(f"  WARN {w['company']} / {w['keyword']}: {w['detail']}")
    print_first_time(per_site)


if __name__ == "__main__":
    main()
