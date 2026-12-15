#!/usr/bin/env python3
"""Normalize pack sizes, compute price per unit, and compute Sayurbox's price index.

Input:  extracted_prices.csv (see knowledge/rules/extraction_schema.md). Only rows with selected = Y are used.
Output: comparison.csv with one row per keyword and company, plus a printed summary and warnings.

    price index            = our lowest unit price / lowest competitor unit price * 100
                             Economy items (subvariant "economy", for example "Ekonomis") count on both sides:
                             they are real price points a shopper sees, even though their quality is lower.
                             --exclude-economy compares regular items only.
    price index with gates = the same, using the price a shopper pays with a gated promo
                             (a promo that needs a minimum basket) where one exists
    regular items only     = the same with economy items left out on both sides. Read with the main index:
                             high on both means our regular price is above the market; high overall but low
                             here means the gap is a competitor's economy item.

Usage: python3 scripts/pipeline/compute_index.py <run>/extracted_prices.csv --out <run>/comparison.csv
"""
import argparse
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib.pricelib import unit_price
from lib.config import own_company
from lib.schema import read_csv, write_csv

OUTPUT_COLUMNS = [
    "keyword", "company", "sku_name", "variant", "subvariant", "chip_label", "pack_size_raw", "price_list",
    "price_final", "promo_flag", "gated_price", "gate_condition", "in_stock", "unit_price", "unit_label",
    "gated_unit_price", "lowest_competitor", "lowest_competitor_sku", "lowest_competitor_unit_price", "price_index",
    "lowest_with_gates", "price_index_with_gates", "price_index_regular", "lowest_competitor_regular",
    "lowest_competitor_regular_sku", "comparable", "confidence", "selection_reason"]
# The row carrying the index is the Sayurbox item with the lowest unit price (regular or economy).


def to_float(value):
    try:
        return float(str(value).strip().replace(",", ""))
    except ValueError:
        return None


def build_items(selected, weight_basis, volume_basis, warnings):
    """One item per selected row, with its unit price (and gated unit price) computed."""
    items = []
    for r in selected:
        price, qty, unit = to_float(r.get("price_final")), to_float(r.get("pack_size_value")), r.get("pack_size_unit")
        result = unit_price(price, qty, unit, weight_basis, volume_basis)
        if result is None:
            warnings.append(f"Cannot normalize: {r.get('company')} / {r.get('keyword')} (price={r.get('price_final')!r}, "
                            f"size={r.get('pack_size_value')!r} {unit!r}). Fix the CSV row.")
            continue
        per_unit, label, cls = result
        gated_price = to_float(r.get("gated_price"))
        gated = unit_price(gated_price, qty, unit, weight_basis, volume_basis) if gated_price is not None else None
        items.append({**{k: r.get(k, "") for k in OUTPUT_COLUMNS},
                      "unit_price": per_unit, "unit_label": label, "unit_class": cls,
                      "gated_price": gated_price if gated_price is not None else "",
                      "gated_unit_price": gated[0] if gated else ""})
    return items


def shopper_price(item):
    """Unit price a shopper pays: the gated promo price if there is one, else the everyday price."""
    return item["gated_unit_price"] if item["gated_unit_price"] != "" else item["unit_price"]


def is_economy(item):
    return (item["subvariant"] or "").strip().lower() == "economy"


def regular_index(items, our_company, include_us):
    """(index, lowest competitor item) on regular items only, or None when either side has no regular item
    or the keyword mixes unit classes."""
    if len({i["unit_class"] for i in items}) > 1:
        return None
    regular = [i for i in items if not is_economy(i)]
    ours = [i for i in regular if i["company"].lower() == our_company.lower()]
    others = [i for i in regular if i["company"].lower() != our_company.lower()]
    if not (ours and others):
        return None
    lowest = min(others + (ours if include_us else []), key=lambda i: i["unit_price"])
    best = min(ours, key=lambda i: i["unit_price"])
    return round(best["unit_price"] / lowest["unit_price"] * 100, 1), lowest


def index_keyword(keyword, items, our_company, include_us, warnings, exclude_economy=False):
    """Fill the index columns of one keyword's items. Returns (rows, summary tuple or None)."""
    if len({i["unit_class"] for i in items}) > 1:
        warnings.append(f"Keyword '{keyword}' mixes unit classes {sorted({i['unit_class'] for i in items})}; no index computed.")
        for i in items:
            i.update(lowest_competitor_unit_price="", lowest_competitor="", lowest_competitor_sku="", price_index="",
                     lowest_with_gates="", price_index_with_gates="", comparable="N")
        return items, None

    keep = lambda i: not (exclude_economy and is_economy(i))
    ours = [i for i in items if i["company"].lower() == our_company.lower() and keep(i)]
    others = [i for i in items if i["company"].lower() != our_company.lower() and keep(i)]
    if not ours:
        warnings.append(f"Keyword '{keyword}': no selected {our_company} item; no index computed.")
    if not others:
        warnings.append(f"Keyword '{keyword}': no selected competitor item; no index computed.")

    pool = others + (ours if include_us else [])
    lowest = min(pool, key=lambda i: i["unit_price"]) if pool else None
    lowest_shopper = min(pool, key=shopper_price) if pool else None
    best = min(ours, key=lambda i: i["unit_price"]) if ours else None          # the item we are indexed on
    best_shopper = min(ours, key=shopper_price) if ours else None
    summary = None
    for i in items:
        i["comparable"] = "Y"
        i["lowest_competitor"] = lowest["company"] if lowest else ""
        i["lowest_competitor_sku"] = lowest["sku_name"] if lowest else ""
        i["lowest_competitor_unit_price"] = round(lowest["unit_price"], 2) if lowest else ""
        i["lowest_with_gates"] = round(shopper_price(lowest_shopper), 2) if lowest_shopper else ""
        i["price_index"] = i["price_index_with_gates"] = ""
        if ours and others and lowest and i is best:
            i["price_index"] = round(i["unit_price"] / lowest["unit_price"] * 100, 1)
            i["price_index_with_gates"] = round(shopper_price(best_shopper) / shopper_price(lowest_shopper) * 100, 1)
        if (i["confidence"] or "").lower() == "low":
            warnings.append(f"Keyword '{keyword}': {i['company']} match is low confidence.")
    if ours and others and lowest:
        gates = "; ".join(f"{o['company']} {o['gate_condition']}" for o in others if o["gated_price"] != "")
        label = lambda i: i["company"] + (" (economy)" if is_economy(i) else "")
        summary = (keyword, round(best["unit_price"] / lowest["unit_price"] * 100, 1),
                   f"{label(best)} vs {label(lowest)}",
                   round(shopper_price(best_shopper) / shopper_price(lowest_shopper) * 100, 1), gates)
    for i in items:
        i["unit_price"] = round(i["unit_price"], 2)
    return items, summary


def print_summary(summary, warnings, out_path, n_rows, regular=()):
    print(f"Wrote {out_path} ({n_rows} rows)\n")
    print(f"{'Keyword':30} {'Index':>7} {'w/ gates':>9}  Our item vs lowest competitor")
    for keyword, index, lowest, index_gated, gates in summary:
        print(f"{keyword[:30]:30} {index:7.1f} {index_gated:9.1f}  {lowest}" + (f"   [gated: {gates}]" if gates else ""))
    if summary:
        print(f"\nAverage index: {sum(s[1] for s in summary) / len(summary):.1f} "
              f"(with gated promos: {sum(s[3] for s in summary) / len(summary):.1f}) across {len(summary)} KVIs")
    if regular:
        print(f"Regular items only: {sum(regular) / len(regular):.1f} across {len(regular)} KVIs")
    if warnings:
        print("\nWARNINGS")
        for w in dict.fromkeys(warnings):
            print(" -", w)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input")
    ap.add_argument("--our-company", default=own_company(), help="default: the own company in competitors.md")
    ap.add_argument("--out", default="comparison.csv")
    ap.add_argument("--weight-basis", type=float, default=100, help="grams per unit price (default 100)")
    ap.add_argument("--volume-basis", type=float, default=100, help="ml per unit price (default 100)")
    ap.add_argument("--include-us-in-lowest", action="store_true", help="include our own price when finding the lowest")
    ap.add_argument("--exclude-economy", action="store_true", help="ignore economy items on both sides (regular items only)")
    args = ap.parse_args()

    selected = [r for r in read_csv(args.input) if (r.get("selected") or "").strip().upper() == "Y"]
    if not selected:
        sys.exit("No rows with selected = Y. Run the selection step first.")

    warnings, by_keyword = [], defaultdict(list)
    for item in build_items(selected, args.weight_basis, args.volume_basis, warnings):
        by_keyword[item["keyword"].strip()].append(item)

    out_rows, summary, regular = [], [], []
    for keyword, items in by_keyword.items():
        reg = None if args.exclude_economy else regular_index(items, args.our_company, args.include_us_in_lowest)
        for i in items:
            i["price_index_regular"] = reg[0] if reg else ""
            i["lowest_competitor_regular"] = reg[1]["company"] if reg else ""
            i["lowest_competitor_regular_sku"] = reg[1]["sku_name"] if reg else ""
        if reg:
            regular.append(reg[0])
        rows, line = index_keyword(keyword, items, args.our_company, args.include_us_in_lowest, warnings,
                                  args.exclude_economy)
        out_rows += rows
        if line:
            summary.append(line)
    write_csv(args.out, OUTPUT_COLUMNS, out_rows)
    print_summary(summary, warnings, args.out, len(out_rows), regular)


if __name__ == "__main__":
    main()
