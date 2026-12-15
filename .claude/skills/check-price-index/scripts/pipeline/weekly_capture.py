#!/usr/bin/env python3
"""Weekly mode: search every site like a shopper, read shortlisted product pages, write pins.

Drives the user's Chrome over the same debugging port as collect_pinned.py (Playwright, CDP). It never
logs in, enters addresses or solves CAPTCHAs. Choosing which items to pin is NOT done here: that is the
judgment step in workflows/weekly.md, made by Claude with the user's confirmation.

Three subcommands:

  capture     Search each keyword on each site (click the search bar, type, Enter), keep the first 12
              organic tiles with product URLs, and check the delivery location once per site.
                weekly_capture.py capture <run> [--sites Sayurbox Segari Astro] [--keywords telur "cabe merah"]
                                                [--extra "Segari=dada ayam boneless@ayam"]
              Writes raw_tiles.json, capture_status.json and one row per tile (source "search-tile") to
              extracted_prices.csv. --extra runs one more search (query@keyword) when the plain keyword
              shows no item that fits the spec; those tiles are marked "supplementary search" in notes.

  read        Open each shortlisted product page and record price, pack size, stock and promo terms.
              The shortlist is a CSV: company,keyword,role,product_url[,chip_label]
              (role: primary | economy | backup; the economy item competes in the index).
                weekly_capture.py read <run> --selections <run>/selections.csv
              Writes the rows (primary and economy = selected Y) to extracted_prices.csv and the pins to
              proposed_pins.csv. Items that are out of stock or have no readable size are listed as
              PROBLEM and left out of the pins.
              Run again after a pick changes and only the changed picks are read: a reading from earlier in
              the same run is reused while it is under REUSE_MINUTES old (page_reads.json; --fresh reads
              every page). A page that could not be read is always read again. A Sayurbox pack size that
              would not select is marked not available in chips.json, so candidates.md shows it.

  chips       List every pack-size option of Sayurbox product pages, with price and whether it can be
              selected, so an economy option ("150 g (Ekonomis)") on a regular product is not missed.
                weekly_capture.py chips <url> [<url> ...]

  write-pins  Replace the rows of the (company, keyword) pairs in proposed_pins.csv inside
              knowledge/config/tracked_skus.csv. Other pairs are untouched. Refuses a row without a
              clean product URL. Run it only after the user confirmed the selection.
                weekly_capture.py write-pins <run>
"""
import argparse
import json
import re
import sys
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib.browser import chrome, new_page
from lib.config import ConfigError, expected_locations, sites
from lib.extractors import load_extractor, read_site_location
from lib.location import assess, describe, last_location, print_first_time
from lib.pricelib import canonical_unit, norm_chip, parse_price, parse_size_range, size_class, to_base
from lib.schema import run_file, save
from lib.kvi import read_kvi_list
from lib.runlog import stage
from lib.search import classify_exception, search_problem, strip_query
from lib.schema import (DEFAULT_CDP, EXTRACT_COLUMNS, KVI_LIST, TRACKED_COLUMNS, TRACKED_SKUS, blank_row,
                        read_csv, write_csv)

MAX_TILES = 12
REUSE_MINUTES = 60                             # a page reading is reused within the same run for this long
ROLES = ("primary", "economy", "backup")       # also the order pins are written in


# ---------------------------------------------------------------- location
def check_location(page, site, label, previous):
    """Once per site, on a page that shows the address. Returns lib.location.assess's {text, ok, state, previous}."""
    ext = load_extractor(site)
    return assess(read_site_location(page, ext)["text"] if ext else "", label, previous)


# ---------------------------------------------------------------- capture
def parse_extras(extras, sites):
    """['Segari=dada ayam boneless@ayam'] -> [(site, query, keyword)]."""
    out = []
    for extra in extras:
        site, _, rest = extra.partition("=")
        query, _, keyword = rest.rpartition("@")
        site = next((s for s in sites if s.lower() == site.strip().lower()), None)
        if not (site and query and keyword):
            sys.exit(f"Bad --extra '{extra}'. Use Site=query@keyword, e.g. \"Segari=dada ayam boneless@ayam\".")
        out.append((site, query.strip(), keyword.strip()))
    return out


def kvi_keywords():
    """KVI ids in knowledge/config/kvi_list.md, in table order."""
    return list(read_kvi_list())


def unit_preference(keyword):
    """The KVI's unit class from its Unit column: 'weight' (per 100 g), 'volume' (per 100 ml) or 'count'."""
    unit = read_kvi_list().get(keyword, {}).get("unit", "").lower()
    return "weight" if unit.endswith(" g") else "volume" if unit.endswith(" ml") else "count" if unit else None


def search_terms():
    """{KVI id: the term typed into each site's search}."""
    return {k: v["search"] for k, v in read_kvi_list().items()}


def search_with_retry(browser, site, query):
    """Run one search in a fresh tab with the site's own search() (scripts/sites/<site>.py), retrying once.

    Returns (tiles, error or None, failure type or None). Type "layout" means the page loaded but gave no
    usable tiles (the site-extractor agent can repair it), "failed" anything else, "build" no search() yet."""
    ext = load_extractor(site)
    if ext is None or not hasattr(ext, "search"):
        return [], f"scripts/sites/{site.lower()}.py has no search() yet", "build"
    tiles, error, kind = [], None, None
    for _ in range(2):                              # pages and pop-ups are flaky
        page = new_page(browser)
        try:
            tiles = ext.search(page, query, MAX_TILES)
            error, kind = search_problem(tiles)
        except Exception as e:
            tiles, error, kind = [], f"{type(e).__name__}: {str(e)[:120]}", classify_exception(e)
        page.close()
        if not error:
            break
    if error:
        tiles = []
    return tiles, error, kind


def tile_rows(raw, captured):
    """One extracted_prices.csv row per tile of the (site, keyword) pairs in `captured`."""
    today = date.today().isoformat()
    rows = []
    for key, value in raw.items():
        site, rest = key.split("|", 1)
        keyword, _, supplementary = rest.partition("#supp:")
        if (site, keyword) not in captured:
            continue
        for t in value["tiles"]:
            row = blank_row(site, keyword, "search-tile", today)
            row.update(rank=t["rank"], sku_name=t["name"], pack_size_raw=t.get("pack_options", ""),
                       price_final=t["price"] or "", price_list=t.get("price_list") or "",
                       promo_flag="Y" if t.get("price_list") else "N", in_stock=t.get("in_stock", "Y"),
                       capture_ref=t["url"], notes=f"supplementary search: {supplementary}" if supplementary else "")
            if "Min. belanja" in (t.get("promo_text") or ""):
                row["gate_condition"] = t["promo_text"].split("%", 1)[-1].strip()
            rows.append(row)
    return rows


def capture_site(cdp, run, site, items, expect, previous):
    """Search every item of one site in its own tab. Returns {"site", "raw", "info"} and touches no
    state shared with other sites."""
    raw, info = {}, dict(previous)
    with stage(run, "collect", site, "playwright"), chrome(cdp) as browser:
        started = time.time()
        page = new_page(browser)
        location = check_location(page, site, expect.get(site.lower()), last_location(site, run.parent, run.name))
        page.close()
        info.pop("location_accepted", None)          # a new reading: an earlier acceptance does not carry over
        info.update(location_text=location["text"], location_ok=location["ok"], location_state=location["state"],
                    location_previous=location["previous"], failures=[])
        if location["ok"] is False:
            info["failures"].append({"keyword": "-", "type": "blocked",
                                     "detail": f"location mismatch: '{location['text']}'"})
            print(f"BLOCKED {site}: location mismatch '{location['text']}'. Tell the user; do not change the address.")
            return {"site": site, "raw": raw, "info": info}
        if location["ok"] is None:                   # prices depend on the address: never assume it
            info["failures"].append({"keyword": "-", "type": "unverified", "detail": describe(info)})
            print(f"UNVERIFIED {site}: {describe(info)}. "
                  "Ask the user whether the address is right before using this site's results.")
        for key, keyword, query in items:
            tiles, error, kind = search_with_retry(browser, site, query)
            raw[key] = {"tiles": tiles, "error": error}
            if error:
                info["failures"].append({"keyword": keyword, "type": kind, "detail": error})
            print(f"{site:9} {query:28} {len(tiles):>2} tiles {error or ''}", flush=True)
        info["seconds"] = round(time.time() - started, 1)
    return {"site": site, "raw": raw, "info": info}


def cmd_capture(args):
    run = Path(args.run_dir)
    run.mkdir(parents=True, exist_ok=True)
    keywords = args.keywords or kvi_keywords()
    try:
        expect = expected_locations()
    except ConfigError as e:
        sys.exit(str(e))
    expect.update({c.strip().lower(): v.strip().lower() for c, _, v in (e.partition("=") for e in args.expect)})
    terms = search_terms()
    unknown = [kw for kw in keywords if kw not in terms]
    if unknown:
        sys.exit(f"Not in kvi_list.md: {', '.join(unknown)}. Use the KVI ids from its first column.")
    jobs = {site: [(f"{site}|{kw}", kw, terms[kw]) for kw in keywords] for site in args.sites}
    for site, query, keyword in parse_extras(args.extra, args.sites):
        jobs[site].append((f"{site}|{keyword}#supp:{query}", keyword, query))

    raw_path, status_path = run_file(run, "raw_tiles.json"), run_file(run, "capture_status.json")
    raw = json.loads(raw_path.read_text()) if raw_path.exists() else {}
    status = json.loads(status_path.read_text()) if status_path.exists() else {}
    # One thread per site, each with its own Playwright connection and tab (the sync API is not
    # thread-safe). Sites share no state; results are merged in site order.
    with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
        futures = [pool.submit(capture_site, args.cdp, run, site, items, expect, status.get(site, {}))
                   for site, items in jobs.items()]
        for future in futures:
            result = future.result()
            raw.update(result["raw"])
            status[result["site"]] = result["info"]
    save(raw_path, json.dumps(raw, ensure_ascii=False, indent=1))
    save(status_path, json.dumps(status, indent=2))

    captured = {(key.split("|")[0], key.split("|")[1].split("#")[0]) for items in jobs.values() for key, _, _ in items}
    csv_path = run_file(run, "extracted_prices.csv")
    kept = [r for r in read_csv(csv_path) if not (r["source"] == "search-tile" and (r["company"], r["keyword"]) in captured)]
    write_csv(csv_path, EXTRACT_COLUMNS, kept + tile_rows(raw, captured))
    print(f"\nraw tiles -> {raw_path}\nstatus    -> {status_path}\nrows      -> {csv_path}")
    print_first_time(status)


# ---------------------------------------------------------------- read product pages
class ChipNotSelected(RuntimeError):
    """The pack size picked for a Sayurbox page would not select: the page stayed on another one."""
    def __init__(self, wanted, shown):
        super().__init__(f"chip '{wanted}' is not the selected one (page shows '{shown}')")
        self.wanted = wanted


def read_product(page, selection):
    """The page's own name, price, list price, pack text, stock, chip and promo terms."""
    page.goto(selection["product_url"], wait_until="domcontentloaded", timeout=40000)
    site = selection["company"].lower()
    ext = load_extractor(selection["company"])
    if ext is None:
        raise RuntimeError(f"no extractor module for {selection['company']}")
    wanted_chip = (selection.get("chip_label") or "").strip()
    if site == "sayurbox":
        ext._wait_for_product(page)
        ext._wait_block_stable(page)
        if wanted_chip:
            ext.select_chip(page, wanted_chip)     # may report False when that chip is already selected
    data = ext.extract(page)
    if wanted_chip and norm_chip(data.get("chip_label")) != norm_chip(wanted_chip):
        raise ChipNotSelected(wanted_chip, data.get("chip_label"))
    return {k: data.get(k) for k in ("name", "price_final", "price_list", "out_of_stock", "chip_label",
                                     "pack_size_text", "gate_text", "gate_min_spend")}


MAX_PACK = 25000                    # g or ml: no tracked pack is larger


def pin_size(data, url, tile_pack, prefer=None):
    """(value, unit) to pin, or None. Evidence in order: a size stated in the name or chip; the middle of the
    page's size range; the search tile's pack text; the size in the URL slug. prefer is the KVI's unit class
    ('weight' for per 100 g): the first size of that class wins, so 'Kim's Tahu 10 pcs' with '500gram' in its
    URL pins 500 g. Without one of that class, the first size found."""
    mid = lambda s: round((s[0] + s[1]) / 2, 1) if s[0] != s[1] else s[0]
    found = []
    for text, ranges in ((data.get("name"), prefer == "weight"), (data.get("chip_label"), prefer == "weight"), (data.get("pack_size_text"), True),
                         (tile_pack, True), (re.sub(r"(?<!\d)-|-(?!\d)", " ", re.sub(r"-\d+/?$", "", url.rsplit("/", 1)[-1])), True)):
        size = parse_size_range(text, prefer) if text else None
        base = to_base(size[1], size[2]) if size else None
        if size and (ranges or size[0] == size[1]) and not (base and base[1] != "count" and base[0] > MAX_PACK):
            found.append((mid(size), size[2]))                  # over MAX_PACK is a misread ("2-pcs-600900-gr")
    return next((s for s in found if prefer and size_class(s[1]) == prefer), found[0] if found else None)


def pin_units(value, unit):
    """Pins store weights in g and counts in pcs."""
    unit = canonical_unit(unit)
    if unit == "kg":
        value, unit = value * 1000, "g"
    return (int(value) if float(value).is_integer() else value), unit


def product_row(selection, data, value, unit, url, today):
    price, list_price = data["price_final"], data.get("price_list")
    row = blank_row(selection["company"], selection["keyword"], "product-page", today)
    row.update(sku_name=data["name"], chip_label=data.get("chip_label") or "", pack_size_value=value, pack_size_unit=unit,
               pack_size_raw=data.get("pack_size_text") or data.get("chip_label") or f"{value} {unit}",
               price_list=list_price or "", price_final=price, promo_flag="Y" if list_price else "N", in_stock="Y",
               subvariant="economy" if selection["role"] == "economy" else "",
               capture_ref=url, selected="Y" if selection["role"] in ("primary", "economy") else "",
               selection_reason=f"{selection['role']} (product page)", confidence="high", notes="weekly",
               gate_condition=data.get("gate_text") or "")
    if data.get("gate_min_spend"):                 # a promo that needs a minimum basket: keep both prices
        row.update(gated_price=price, price_final=list_price or price, gate_min_spend=data["gate_min_spend"],
                   promo_type="Gated (min spend)", promo_flag="Y",
                   notes="weekly; gated promo, price_final is the everyday list price")
    return row


def read_site(cdp, items, tile_pack, today):
    """Read every shortlisted page of one site in its own tab. `items` is [(index, selection)].
    Returns one dict per item: {"index", "problem"} or {"index", "row", "pin"}."""
    results = []
    with chrome(cdp) as browser:
        page = new_page(browser)
        for index, s in items:
            url, label = strip_query(s["product_url"]), f"{s['company']} / {s['keyword']} / {s['role']}"
            try:
                data = read_product(page, {**s, "product_url": url})
            except Exception as e:
                result = {"index": index, "unread": True,
                          "problem": f"{label}: could not read page ({type(e).__name__}: {str(e)[:100]})"}
                if isinstance(e, ChipNotSelected):
                    result["chip_failed"] = [url, e.wanted]
                    result["problem"] += "; marked not available in candidates.md"
                results.append(result)
                continue
            if data.get("out_of_stock"):
                results.append({"index": index, "problem": f"{label}: out of stock, not pinned ({data.get('name')})"})
                continue
            size = pin_size(data, url, tile_pack.get(url, ""), unit_preference(s["keyword"]))
            if not size or data.get("price_final") is None:
                results.append({"index": index, "problem": f"{label}: no readable pack size or price, not pinned ({data.get('name')})"})
                continue
            value, unit = pin_units(*size)
            row = product_row(s, data, value, unit, url, today)
            pin = {"company": s["company"], "keyword": s["keyword"], "role": s["role"], "sku_name": data["name"],
                   "pack_size_value": value, "pack_size_unit": unit, "product_url": url,
                   "pinned_on": today, "chip_label": data.get("chip_label") or ""}
            gated = f"  gated Rp{row['gated_price']}" if row["gated_price"] != "" else ""
            print(f"{s['company']:9} {s['keyword']:13} {s['role']:8} {data['name'][:38]:38} {value}{unit:>3} Rp{row['price_final']}{gated}", flush=True)
            results.append({"index": index, "row": row, "pin": pin})
        page.close()
    return results


def read_key(s):
    """What a page reading depends on: the pick's site, keyword, role, URL and pack size."""
    return "|".join([s["company"], s["keyword"], s["role"], strip_query(s["product_url"]),
                     (s.get("chip_label") or "").strip()])


def split_reads(selections, cache, now, max_age=REUSE_MINUTES * 60):
    """(reused, to_read): the readings of picks read earlier in this run, under max_age seconds old, put at
    their place in the selection; and the picks still to read, as [(index, selection)]."""
    reused, to_read = [], []
    for i, s in enumerate(selections):
        hit = cache.get(read_key(s))
        if hit and now - hit["t"] <= max_age:
            reused.append({**hit["result"], "index": i})
        else:
            to_read.append((i, s))
    return reused, to_read


def remember_reads(cache, items, results, now, max_age=REUSE_MINUTES * 60):
    """The cache with this round's readings added and expired ones dropped. A page that could not be read
    is never kept, so the next round tries it again."""
    picks = {i: s for i, s in items}
    for r in results:
        if not r.get("unread"):
            cache[read_key(picks[r["index"]])] = {"t": now, "result": {k: v for k, v in r.items() if k != "index"}}
    return {k: v for k, v in cache.items() if now - v["t"] <= max_age}


def mark_unselectable(chips, failed):
    """Mark each picked pack size that would not select as not available, so candidates.md shows it."""
    for url, wanted in failed:
        for c in chips.get(url, []):
            if norm_chip(c["label"]) == norm_chip(wanted):
                c["selectable"] = False
    return chips


def cmd_read(args):
    run, today = Path(args.run_dir), date.today().isoformat()
    selections = read_csv(args.selections)
    if not selections:
        sys.exit(f"No rows in {args.selections}.")
    for s in selections:
        if s.get("role") not in ROLES:
            sys.exit(f"Unknown role '{s.get('role')}' for {s.get('company')} / {s.get('keyword')}. Use one of: {', '.join(ROLES)}.")
        if not (s.get("product_url") or "").startswith("http"):
            sys.exit(f"Selection without a product_url: {s.get('company')} / {s.get('keyword')} / {s.get('role')}. "
                     f"Every row needs a URL (see workflows/weekly.md, Product URLs).")
    raw_path = run_file(run, "raw_tiles.json")
    raw = json.loads(raw_path.read_text()) if raw_path.exists() else {}
    tile_pack = {t["url"]: t.get("pack_options", "") for v in raw.values() for t in v["tiles"]}
    # every selected pair is read again in full, so earlier page reads of those pairs go, including picks
    # dropped from the selection since (otherwise a dropped pick stays in the index)
    redone = {(s["company"], s["keyword"]) for s in selections}
    csv_path = run_file(run, "extracted_prices.csv")
    rows = [r for r in read_csv(csv_path) if not (r["source"] == "product-page" and (r["company"], r["keyword"]) in redone)]

    cache_path, now = run_file(run, "page_reads.json"), time.time()
    cache = json.loads(cache_path.read_text()) if cache_path.exists() and not args.fresh else {}
    reused, to_read = split_reads(selections, cache, now)
    if reused:
        print(f"reusing {len(reused)} page readings from earlier in this run (under {REUSE_MINUTES} min old); "
              f"reading {len(to_read)} pages")
    by_site = defaultdict(list)                      # company -> [(position in the selection file, selection)]
    for i, s in to_read:
        by_site[s["company"]].append((i, s))
    fresh = []
    if by_site:
        with stage(run, "extract", "-", "playwright"):
            # One thread per site with its own connection and tab; results are put back in file order.
            with ThreadPoolExecutor(max_workers=len(by_site)) as pool:
                futures = [pool.submit(read_site, args.cdp, items, tile_pack, today) for items in by_site.values()]
                fresh = [r for f in futures for r in f.result()]
    save(cache_path, json.dumps(remember_reads(cache, to_read, fresh, now), ensure_ascii=False), encoding="utf-8")
    failed = [r["chip_failed"] for r in fresh if r.get("chip_failed")]
    chips_path = run_file(run, "chips.json")
    if failed and chips_path.exists():
        chips = mark_unselectable(json.loads(chips_path.read_text()), failed)
        save(chips_path, json.dumps(chips, ensure_ascii=False, indent=1), encoding="utf-8")
    results = sorted(reused + fresh, key=lambda r: r["index"])
    pins, problems = [], []
    for r in results:
        if r.get("problem"):
            problems.append(r["problem"])
        else:
            rows.append(r["row"])
            pins.append(r["pin"])
    write_csv(csv_path, EXTRACT_COLUMNS, rows)
    write_csv(run_file(run, "proposed_pins.csv"), TRACKED_COLUMNS, pins)
    save(run_file(run, "read_problems.json"), json.dumps(problems, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n{len(pins)} pins -> {run_file(run, 'proposed_pins.csv')}")
    for problem in problems:
        print("PROBLEM", problem)


# ---------------------------------------------------------------- chips
def cmd_chips(args):
    ext = load_extractor("Sayurbox")
    found = {}
    with chrome(args.cdp) as browser:
        page = new_page(browser)
        for url in args.urls:
            try:
                page.goto(strip_query(url), wait_until="domcontentloaded", timeout=40000)
                found[strip_query(url)] = chips = ext.list_chips(page, prices=args.prices)
            except Exception as e:
                print(f"\n{strip_query(url)}\n  could not read chips ({type(e).__name__})")
                continue
            print(f"\n{strip_query(url)}")
            for c in chips:
                state = "" if c["selectable"] else "  (not available)"
                price = f"Rp{c['price_final']}" + (f" (list {c['price_list']})" if c["price_list"] else "") if c["price_final"] else "-"
                print(f"  {c['label']:42} {price}{state}")
        page.close()
    if args.json:
        save(Path(args.json), json.dumps(found, ensure_ascii=False, indent=1), encoding="utf-8")


# ---------------------------------------------------------------- write pins
def cmd_write_pins(args):
    proposed = read_csv(run_file(Path(args.run_dir), "proposed_pins.csv"))
    if not proposed:
        sys.exit("proposed_pins.csv is empty or missing. Run the read step first.")
    bad = [r for r in proposed if not re.fullmatch(r"https?://[^?#\s]+", r.get("product_url") or "")]
    if bad:
        sys.exit("Refusing to write: rows without a clean product URL: "
                 + "; ".join(f"{r['company']}/{r['keyword']}/{r['role']}" for r in bad))
    groups = {}                                    # (company, keyword) -> rows, in file order
    for r in read_csv(args.tracked):
        groups.setdefault((r["company"], r["keyword"]), []).append(r)
    refreshed = {}
    for r in proposed:
        refreshed.setdefault((r["company"], r["keyword"]), []).append(r)
    for pair, rows in refreshed.items():
        if not any(r["role"] == "primary" for r in rows):
            print(f"NOTE {pair[0]} / {pair[1]}: no primary survived, the old pins for this pair are kept.")
            continue
        groups[pair] = sorted(rows, key=lambda r: ROLES.index(r["role"]))     # replaces in place, or appends
    write_csv(args.tracked, TRACKED_COLUMNS, [r for rows in groups.values() for r in rows], crlf=True)
    print(f"wrote {sum(len(v) for v in groups.values())} rows to {args.tracked}; {len(refreshed)} (company, keyword) pairs refreshed")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("capture")
    c.add_argument("run_dir")
    c.add_argument("--sites", nargs="*", default=sites())
    c.add_argument("--keywords", nargs="*", default=None, help="default: every keyword in knowledge/config/kvi_list.md")
    c.add_argument("--extra", nargs="*", default=[], metavar="SITE=QUERY@KEYWORD")
    c.add_argument("--expect", nargs="*", default=[], metavar="COMPANY=TEXT",
                   help="an expected location label for this run, over knowledge/config/local_settings.json")
    c.add_argument("--cdp", default=DEFAULT_CDP)
    r = sub.add_parser("read")
    r.add_argument("run_dir")
    r.add_argument("--selections", required=True)
    r.add_argument("--fresh", action="store_true", help="read every page again, reusing nothing from this run")
    r.add_argument("--cdp", default=DEFAULT_CDP)
    k = sub.add_parser("chips")
    k.add_argument("urls", nargs="+")
    k.add_argument("--json", default=None, help="also write {url: [chips]} to this file")
    k.add_argument("--prices", action="store_true", help="click every option to read its price (slower)")
    k.add_argument("--cdp", default=DEFAULT_CDP)
    w = sub.add_parser("write-pins")
    w.add_argument("run_dir")
    w.add_argument("--tracked", default=str(TRACKED_SKUS))
    args = ap.parse_args()
    {"capture": cmd_capture, "read": cmd_read, "chips": cmd_chips, "write-pins": cmd_write_pins}[args.cmd](args)


if __name__ == "__main__":
    main()
