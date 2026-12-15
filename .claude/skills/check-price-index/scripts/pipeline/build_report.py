#!/usr/bin/env python3
"""Write <run>/report.md from a run's comparison.csv. No model involved.

Every number in the report comes from the run files; Claude reads the result, adds any judgment the
data cannot show, and reports what to act on. Layout: knowledge/rules/report_template.md.

Reads:  comparison.csv, extracted_prices.csv, and whichever of collect_status.json (daily),
        capture_status.json (weekly) and qa_report.json exist.

Usage: python3 scripts/pipeline/build_report.py <run> [--our-company <name>]   (default: the own company in competitors.md)
"""
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib.config import own_company
from lib.kvi import read_kvi_list
from lib.location import first_time
from lib.schema import read_csv, run_file, save

PARITY_MAX = 105          # index above this is "more than 5% above the cheapest"


# ---------------------------------------------------------------- formatting
def rp(value):
    return f"Rp {float(value):,.0f}"


def number(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def is_economy(row):
    return (row.get("subvariant") or "").strip().lower() == "economy"


def shopper(row):
    """Unit price a shopper pays: the gated promo price if there is one, else the everyday price."""
    return number(row.get("gated_unit_price")) if number(row.get("gated_unit_price")) is not None else number(row["unit_price"])


def main_index(row):
    """The index the report leads with: with gated promos (both sides), else the everyday one."""
    return number(row.get("price_index_with_gates")) if number(row.get("price_index_with_gates")) is not None else number(row["price_index"])


def add_gated_view(indexed, by_keyword, our_company):
    """On each indexed row: the lowest competitor item at the price a shopper pays (gated_lowest) and the regular-items
    index at that price (regular_gated), which comparison.csv does not carry."""
    for r in indexed:
        items = by_keyword[r["keyword"]]
        others = [i for i in items if i["company"] != our_company]
        r["gated_lowest"] = min(others, key=shopper) if others else None
        r["regular_gated"] = None
        if r.get("price_index_regular") not in ("", None):                # empty when a side has no regular item or units differ
            ours = [shopper(i) for i in items if i["company"] == our_company and not is_economy(i)]
            theirs = [shopper(i) for i in others if not is_economy(i)]
            if ours and theirs:
                r["regular_gated"] = round(min(ours) / min(theirs) * 100, 1)


def tag(row):
    return " (economy)" if is_economy(row) else ""


def table(header, rows):
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(lines)


# ---------------------------------------------------------------- sections
def summary(indexed, our_company):
    """Counts and the biggest gaps, from the rows that carry an index (one per keyword). Every figure counts gated
    promos (main_index); the everyday index follows as "without gated promos"."""
    values = [(r, main_index(r)) for r in indexed if main_index(r) is not None]
    if not values:
        return "- No index could be computed for this run."
    index = [v for _, v in values]
    everyday = [number(r["price_index"]) for r, _ in values if number(r["price_index"]) is not None]
    cheapest = sum(v < 100 for v in index)
    parity = sum(100 <= v <= PARITY_MAX for v in index)
    expensive = [(r, v) for r, v in values if v > PARITY_MAX]
    regular = [x for x in (r.get("regular_gated", number(r.get("price_index_regular"))) for r, _ in values) if x is not None]
    lines = [f"- Average price index: **{sum(index) / len(index):.1f}**"
             + (f"; regular items only: {sum(regular) / len(regular):.1f}" if regular else "")
             + (f"; without gated promos: {sum(everyday) / len(everyday):.1f}" if everyday else ""),
             f"- Items where {our_company} is cheapest (index below 100): {cheapest} of {len(values)}",
             f"- Items at parity (index 100 to {PARITY_MAX}): {parity}",
             f"- Items more than 5% above the cheapest (index above {PARITY_MAX}): {len(expensive)}"]
    if expensive:
        worst = sorted(expensive, key=lambda x: -x[1])[:3]
        def against(r):
            low = r.get("gated_lowest")
            if not low:
                return r["lowest_competitor"] + (" economy item" if r["lowest_is_economy"] else "")
            return low["company"] + (" economy item" if is_economy(low) else "") + (" min-spend promo" if low.get("gated_unit_price") not in ("", None) else "")
        lines.append("- **Act on first:** " + "; ".join(f"{r['keyword']} ({v:.1f}, vs {against(r)}, {v - 100:.0f}% above)" for r, v in worst))
    else:
        lines.append(f"- Nothing is more than 5% above the cheapest alternative.")
    return "\n".join(lines)


def items_table(by_keyword, companies, our_company):
    header = ["Keyword", "Unit"] + companies + ["Lowest competitor", "Price index", "Without gated promos", "Regular items only"]
    rows = []
    for keyword, items in by_keyword.items():
        indexed = next((i for i in items if i["price_index"] != ""), None)
        cells = []
        for company in companies:
            own = sorted((i for i in items if i["company"] == company), key=is_economy)
            cells.append("<br>".join(
                f"{rp(i['unit_price'])}{' economy' if is_economy(i) else ''}"
                f"{' (gated ' + rp(i['gated_unit_price']) + ')' if i['gated_unit_price'] != '' else ''}"
                for i in own) or "-")
        low = indexed.get("gated_lowest") if indexed else None
        lowest = (f"{low['company']} - {low['sku_name']}" if low else f"{indexed['lowest_competitor']} - {indexed['lowest_competitor_sku']}") if indexed else "-"
        regular = indexed.get("regular_gated", indexed.get("price_index_regular")) if indexed else None
        rows.append([keyword, items[0]["unit_label"]] + cells
                    + [lowest, f"**{main_index(indexed)}**" if indexed else "-", indexed["price_index"] if indexed else "-",
                       regular if regular not in (None, "") else "-"])
    return table(header, rows)


def gated_section(items):
    gated = [i for i in items if i["gated_price"] != ""]
    caps = [i for i in items if i["gated_price"] == "" and i["gate_condition"]]
    lines = []
    if gated:
        index_with_gates = {i["keyword"]: i["price_index_with_gates"] for i in items if i["price_index"] != ""}
        lines.append(table(["Site", "KVI", "Everyday price", "Gated price", "Discount", "Index with gated promos", "Condition"],
                           [[i["company"], i["keyword"], rp(i["price_final"]), rp(i["gated_price"]),
                             f"{(1 - number(i['gated_price']) / number(i['price_final'])) * 100:.0f}%",
                             index_with_gates.get(i["keyword"]) or "-", i["gate_condition"]]
                            for i in gated]))
    else:
        lines.append("None found.")
    if caps:
        lines.append("\nPer-order caps (no minimum spend, price unchanged): "
                     + "; ".join(f"{i['company']} {i['keyword']} - {i['gate_condition']}" for i in caps))
    return "\n".join(lines)


def flags_section(items, extracted, statuses, qa):
    lines = []
    promos = [i for i in items if i["price_list"] and number(i["price_list"]) and number(i["price_final"]) < number(i["price_list"])]
    lines.append("- Promos active: " + ("; ".join(
        f"{i['company']} {i['keyword']} ({rp(i['price_list'])} to {rp(i['price_final'])})" for i in promos) or "none"))
    low = [i for i in items if (i["confidence"] or "").lower() == "low"]
    medium = [i for i in items if (i["confidence"] or "").lower() == "medium"]
    lines.append("- Low-confidence matches: " + ("; ".join(f"{i['company']} {i['keyword']}" for i in low) or "none"))
    if medium:
        lines.append("- Medium confidence (backup used, or the page states no pack size): "
                     + "; ".join(f"{i['company']} {i['keyword']}" for i in medium))
    backups = [r for r in extracted if "backup used" in (r.get("notes") or "")]
    if backups:
        lines.append("- Backups used: " + "; ".join(
            f"{r['company']} {r['keyword']} ({re.search(r'backup used[^;]*', r['notes']).group(0)})" for r in backups))
    out_of_stock = [r for r in extracted if r.get("in_stock") == "N" and r.get("selected") == "Y"]
    if out_of_stock:
        lines.append("- Out of stock: " + "; ".join(f"{r['company']} {r['keyword']}" for r in out_of_stock))
    problems = []
    for status in statuses:
        problems += [f"{f['company']} {f['keyword']}: {f['type']} ({f['detail']})" for f in status.get("failures", [])]
        problems += [f"{w['company']} {w['keyword']}: {w['detail']}" for w in status.get("warnings", [])]
    if qa:
        reported = {(f["company"], f["keyword"]) for s in statuses for f in s.get("failures", [])}
        problems += [f"{c} {k}: {why}" for c, k, why in qa.get("fallback_pairs", []) if (c, k) not in reported]
        problems += [f"{c}: {s['failure_type']} ({'; '.join(s['reasons'])})" for c, s in qa.get("sites", {}).items()
                     if s.get("status") == "fail"]
        problems += list(qa.get("warnings", []))
    no_index = sorted({i["keyword"] for i in items} - {i["keyword"] for i in items if i["price_index"] != ""})
    if no_index:
        lines.append("- No index computed (no " + own_company() + " item, no competitor item, or units that cannot be compared): " + ", ".join(no_index))
    lines.append("- Blocked, failed or unverified: " + ("; ".join(dict.fromkeys(" ".join(p.split()) for p in problems)) or "none"))
    return "\n".join(lines)


def appendix_table(items, extracted):
    notes = {(r["company"], r["keyword"], r["sku_name"], r.get("chip_label") or ""): r for r in extracted if r.get("selected") == "Y"}
    rows = []
    for i in items:
        src = notes.get((i["company"], i["keyword"], i["sku_name"], i["chip_label"]), {})
        rows.append([i["keyword"], i["company"] + tag(i), i["sku_name"] + (f" [{i['chip_label']}]" if i["chip_label"] else ""),
                     i["pack_size_raw"], rp(i["price_final"]), f"{rp(i['unit_price'])} {i['unit_label']}",
                     i["confidence"], src.get("capture_ref", "")])
    return table(["KVI", "Site", "Item", "Pack", "Price", "Unit price", "Confidence", "Product URL"], rows)


# ---------------------------------------------------------------- whole report
def render(run_name, items, extracted, statuses, qa, our_company):
    for i in items:                                   # lets the summary say when the lowest is an economy item
        i["lowest_is_economy"] = any(j["company"] == i["lowest_competitor"] and j["sku_name"] == i["lowest_competitor_sku"]
                                     and is_economy(j) for j in items)
    rank = {k: n for n, k in enumerate(read_kvi_list())}          # kvi_list.md order: most important to the basket first
    items = sorted(items, key=lambda i: rank.get(i["keyword"].strip(), len(rank)))
    by_keyword = {}
    for i in items:
        by_keyword.setdefault(i["keyword"], []).append(i)
    companies = [our_company] + sorted({i["company"] for i in items} - {our_company})
    locations = {c: info.get("location_text") for s in statuses for c, info in s.get("sites", {}).items()}
    location = "; ".join(f"{c}: {' '.join(str(t).split()) or 'not read'}" for c, t in locations.items()) or "not recorded"
    recorded = {c: t for s in statuses for c, t in first_time(s.get("sites", {})).items()}
    if recorded:                                  # no earlier reading to compare with: later runs stop if it changes
        location += ("\n\nDelivery location recorded for the first time (later runs stop if it changes):\n"
                     + "\n".join(f"- {c}: {t}" for c, t in recorded.items()))
    date = (extracted[0].get("run_date") if extracted else "") or run_name.split("_")[0]
    indexed = [next((i for i in group if i["price_index"] != ""), None) for group in by_keyword.values()]
    add_gated_view([r for r in indexed if r], by_keyword, our_company)
    return "\n\n".join([
        f"# Competitor Price Benchmark: {run_name}",
        f"Run date: {date}\n\nDelivery location: {location}\n\nCompetitors: {', '.join(companies[1:]) or 'none'}\n\n"
        f"Index definition: {our_company} lowest unit price / lowest competitor unit price x 100. Economy items (Ekonomis) "
        f"count on both sides. Gated promos count: where a promo needs a minimum basket, the index uses that price, on both sides; "
        f"\"without gated promos\" uses everyday prices only.",
        "## Summary\n" + summary([r for r in indexed if r], our_company),
        "## Item comparison\n" + items_table(by_keyword, companies, our_company),
        "## Gated promos\n" + gated_section(items),
        "## Flags\n" + flags_section(items, extracted, statuses, qa),
        "## Appendix\n" + appendix_table(items, extracted)
        + "\n\nFull extracted data: extracted_prices.csv. Computed comparison: comparison.csv."]) + "\n"


def load_status(run):
    """collect_status.json (daily) and capture_status.json (weekly) as {"sites", "failures", "warnings"}."""
    out = []
    daily, weekly = run_file(run, "collect_status.json"), run_file(run, "capture_status.json")
    if daily.exists():
        out.append(json.loads(daily.read_text()))
    if weekly.exists():
        sites = json.loads(weekly.read_text())
        out.append({"sites": sites, "failures": [{"company": c, **f} for c, info in sites.items() for f in info.get("failures", [])]})
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run_dir")
    ap.add_argument("--our-company", default=own_company())
    args = ap.parse_args()
    run = Path(args.run_dir)
    items = read_csv(run_file(run, "comparison.csv"))
    if not items:
        sys.exit(f"No comparison.csv in {run}. Run compute_index.py first.")
    statuses = load_status(run)
    qa = json.loads((run_file(run, "qa_report.json")).read_text()) if (run_file(run, "qa_report.json")).exists() else None
    report = render(run.name, items, read_csv(run_file(run, "extracted_prices.csv")), statuses, qa, args.our_company)
    save(run_file(run, "report.md"), report, encoding="utf-8")
    print(f"wrote {run_file(run, 'report.md')}")


if __name__ == "__main__":
    main()
