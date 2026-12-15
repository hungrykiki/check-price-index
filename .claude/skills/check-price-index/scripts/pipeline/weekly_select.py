#!/usr/bin/env python3
"""The mechanical parts of the weekly selection, so the model only does the judgment. No model involved.

  candidates  <run>   write <run>/candidates.md: per keyword, the spec and its size band; per site, the current
                      pins (and whether they still appear in this week's results), every tile with its flags
                      (size in band, economy, current pin, out of stock), and the Sayurbox pack options.
  validate    <run>   check <run>/selections.csv. Errors (exit 1) must be fixed before the pages are read;
                      warnings go to the confirmation.
  confirm     <run>   write <run>/confirm.md after the pages are read: the confirmation table, gaps, problems,
                      size-band warnings and what changes against the current pins.

weekly_run.py calls these at the right point; they can also be run by hand.
"""
import json
import re
import sys
from collections import OrderedDict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib.pricelib import parse_size_range, to_base, unit_price
from lib.schema import KVI_LIST, TRACKED_SKUS, read_csv, run_file, save
from lib.config import sites, url_prefixes
from lib.kvi import read_kvi_list
from lib.search import strip_query

SITES = sites()                  # knowledge/config/competitors.md, in table order
ROLES = ("primary", "economy", "backup")
SITE_DOMAINS = url_prefixes()   # {company: product URL prefix without the scheme}
ECONOMY_MARKERS = ("ekonomis", "value", "hemat")
SINGLE_SIZE_SLACK = 0.2          # a spec that names one size ("500 g") accepts +/- 20%
SELECTION_COLUMNS = ["company", "keyword", "role", "product_url", "chip_label", "spec", "selection_reason", "confidence"]
REQUIRED = SELECTION_COLUMNS[:4]
MAX_BACKUPS = 2


# ---------------------------------------------------------------- spec
def kvi_specs(path=KVI_LIST):
    """OrderedDict {KVI id: comparable spec}, in table order."""
    return OrderedDict((k, v["spec"]) for k, v in read_kvi_list(path).items())


def spec_band(hint):
    """(low, high, class) in g, ml or count from a spec hint: "100 to 250 g", "500 g" (+/- 20%), "10 butir",
    "5 kg pack". None when the hint names no size."""
    hint = hint or ""
    unit_re = r"(g|gram|gr|kg|ml|l|liter|butir|pcs)\b"
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:to|-|–)\s*(\d+(?:[.,]\d+)?)\s*" + unit_re, hint, re.I)
    if m:
        low, high, unit = float(m.group(1).replace(",", ".")), float(m.group(2).replace(",", ".")), m.group(3)
    else:
        m = re.search(r"(\d+(?:[.,]\d+)?)\s*" + unit_re, hint, re.I)
        if not m:
            return None
        value, unit = float(m.group(1).replace(",", ".")), m.group(2)
        low, high = value * (1 - SINGLE_SIZE_SLACK), value * (1 + SINGLE_SIZE_SLACK)
    lo, hi = to_base(low, unit), to_base(high, unit)
    return (lo[0], hi[0], lo[1]) if lo and hi else None


def size_fit(low, high, unit, band):
    """True if the size [low, high] overlaps the band, False if not, None if it cannot be compared."""
    if band is None or low is None:
        return None
    lo, hi = to_base(low, unit), to_base(high, unit)
    if not (lo and hi) or lo[1] != band[2]:
        return None
    return lo[0] <= band[1] * 1.001 and hi[0] >= band[0] * 0.999


def tile_fit(pack_text, band):
    """size_fit for a tile's pack text. A tile listing several pack sizes ("4 Pcs, 6 Pcs +5 Lainnya") shows only
    its default size, so it cannot be judged from the tile: None."""
    if not pack_text or "," in pack_text or "lainnya" in pack_text.lower():
        return None
    size = parse_size_range(pack_text)
    return size_fit(*size, band) if size else None


def typical_band(proposed, keyword):
    """For a keyword whose spec names no size: half to twice the median size of its primaries (same unit class).
    Catches a family pack or a sample size compared with regular packs. None if there are no primaries."""
    sizes = [to_base(float(p["pack_size_value"]), p["pack_size_unit"]) for p in proposed
             if p["keyword"] == keyword and p["role"] == "primary" and p.get("pack_size_value")]
    sizes = [s for s in sizes if s]
    if not sizes:
        return None
    unit_class = max({c for _, c in sizes}, key=[c for _, c in sizes].count)
    values = sorted(v for v, c in sizes if c == unit_class)
    median = values[len(values) // 2]
    return median / 2, median * 2, unit_class


def is_economy(name, chip=""):
    text = f"{name} {chip}".lower()
    return any(m in text for m in ECONOMY_MARKERS)


def mark(fit):
    return {True: "in band", False: "OUT OF BAND", None: "size ?"}[fit]


# ---------------------------------------------------------------- run files
def load(run):
    run = Path(run)
    raw = json.loads((run_file(run, "raw_tiles.json")).read_text()) if (run_file(run, "raw_tiles.json")).exists() else {}
    status = json.loads((run_file(run, "capture_status.json")).read_text()) if (run_file(run, "capture_status.json")).exists() else {}
    chips = json.loads((run_file(run, "chips.json")).read_text()) if (run_file(run, "chips.json")).exists() else {}
    return raw, status, chips


def searches_for(raw, site, keyword):
    """[(label, tiles)] for one site and keyword: the plain search first, then extra searches."""
    out = []
    for key, value in raw.items():
        s, rest = key.split("|", 1)
        kw, _, extra = rest.partition("#supp:")
        if s == site and kw == keyword:
            out.append((f'extra search "{extra}"' if extra else f'search "{keyword}"', value.get("tiles", [])))
    return sorted(out, key=lambda x: x[0].startswith("extra"))


def several_sizes(pack_text):
    """True if a tile's pack text lists more than one size ("4 Pcs, 6 Pcs +5 Lainnya")."""
    text = pack_text or ""
    return "," in text or "lainnya" in text.lower()


def chip_candidates(raw, tracked, per_keyword=2):
    """Sayurbox pages worth opening for their pack options. A page with one size has nothing to list, so:
    current pins whose tile shows several sizes, or that are pinned to a chip; plus the top tiles per keyword
    that show several sizes."""
    tiles = {t["url"]: t for key, v in raw.items() if key.startswith("Sayurbox|") for t in v.get("tiles", [])}
    urls = []
    for r in tracked:
        url = r.get("product_url")
        if r["company"] != "Sayurbox" or not url:
            continue
        if (r.get("chip_label") or "").strip() or several_sizes(tiles.get(url, {}).get("pack_options")):
            urls.append(url)
    for key, value in raw.items():
        if key.startswith("Sayurbox|"):
            urls += [t["url"] for t in value.get("tiles", []) if several_sizes(t.get("pack_options"))][:per_keyword]
    return list(dict.fromkeys(u for u in urls if u))


# ---------------------------------------------------------------- candidates.md
def candidates_md(run, specs=None, tracked=None):
    raw, status, chips = load(run)
    specs = specs if specs is not None else kvi_specs()
    tracked = tracked if tracked is not None else read_csv(TRACKED_SKUS)
    keywords = [k for k in specs if any(key.split("|", 1)[1].partition("#supp:")[0] == k for key in raw)]
    lines = [f"# Candidates: {Path(run).name}", "",
             "Choose under `knowledge/rules/selection_rules.md` and write `selections.csv`. Flags are mechanical "
             "checks only: the variant and cut are your judgment.", ""]
    for site, info in status.items():
        for f in info.get("failures", []):
            lines.append(f"- **{site}: {f['type']}** {f.get('keyword', '')}: {f['detail']}")
    for keyword in keywords:
        band = spec_band(specs.get(keyword))
        band_text = f"{band[0]:g} to {band[1]:g} {'g' if band[2] == 'weight' else 'ml' if band[2] == 'volume' else 'pcs'}" if band else "none in the hint"
        lines += ["", f"## {keyword}", f"Spec hint: {specs.get(keyword) or '-'}  ", f"Size band: {band_text}"]
        for site in SITES:
            searches = searches_for(raw, site, keyword)
            if not searches:
                continue
            all_urls = {t["url"]: t for _, tiles in searches for t in tiles}
            lines += ["", f"### {site}"]
            pins = [r for r in tracked if r["company"] == site and r["keyword"] == keyword]
            if pins:
                lines.append("Current pins:")
                for r in pins:
                    seen = "in results" if r["product_url"] in all_urls else "NOT in this week's results"
                    chip = f" [{r['chip_label']}]" if r.get("chip_label") else ""
                    lines.append(f"- {r['role']}: {r['sku_name']}{chip}, {r['pack_size_value']} {r['pack_size_unit']} ({seen}) {r['product_url']}")
            else:
                lines.append("Current pins: none")
            pinned = {}
            for r in pins:
                pinned.setdefault(r["product_url"], []).append(r["role"] + (f" [{r['chip_label']}]" if r.get("chip_label") else ""))
            for label, tiles in searches:
                lines += ["", f"{label}:", "", "| # | Item | Pack | Price | Flags | URL |", "|---|---|---|---|---|---|"]
                for t in tiles:
                    flags = [mark(tile_fit(t.get("pack_options"), band))]
                    if is_economy(t.get("name", "")):
                        flags.append("economy")
                    if t["url"] in pinned:
                        flags.append("pinned " + " + ".join(pinned[t["url"]]))
                    if t.get("in_stock") == "N":
                        flags.append("OUT OF STOCK")
                    if t.get("sponsored") == "Y":
                        flags.append("sponsored")
                    price = f"{t['price']:,.0f}" if t.get("price") else "-"
                    lines.append(f"| {t.get('rank', '')} | {t.get('name', '')} | {t.get('pack_options', '')} | {price} | "
                                 f"{', '.join(flags)} | {t['url']} |")
            for url in [u for u in chips if u in all_urls or u in pinned]:
                options = "; ".join(f"{c['label']} Rp{c['price_final']:,.0f}" + ("" if c["selectable"] else " (not available)")
                                    if c.get("price_final") else f"{c['label']}" + ("" if c["selectable"] else " (not available)")
                                    for c in chips[url])
                name = all_urls.get(url, {}).get("name") or next((r["sku_name"] for r in pins if r["product_url"] == url), url)
                lines.append(f"\nPack options of {name}: {options}")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- validate
def validate(selections, specs, raw):
    """(errors, warnings) for selections.csv rows. Errors block the read step."""
    errors, warnings = [], []
    if not selections:
        return ["selections.csv is empty or missing"], []
    missing = [c for c in REQUIRED if c not in selections[0]]
    if missing:
        return [f"selections.csv is missing columns: {', '.join(missing)} (format: {','.join(SELECTION_COLUMNS)})"], []
    tiles = {t["url"]: (key, t) for key, v in raw.items() for t in v.get("tiles", [])}
    seen, per_pair = set(), {}
    for i, s in enumerate(selections, start=2):
        where = f"row {i} ({s.get('company')} / {s.get('keyword')} / {s.get('role')})"
        url = (s.get("product_url") or "").strip()
        if s.get("company") not in SITES:
            errors.append(f"{where}: unknown company")
        if s.get("keyword") not in specs:
            errors.append(f"{where}: keyword is not in kvi_list.md")
        if s.get("role") not in ROLES:
            errors.append(f"{where}: role must be one of {', '.join(ROLES)}")
        if not re.fullmatch(r"https?://[^?#\s]+", url):
            errors.append(f"{where}: product_url must be an absolute URL without query string")
        elif s.get("company") in SITE_DOMAINS and SITE_DOMAINS[s["company"]] not in url:
            errors.append(f"{where}: product_url is not a {s['company']} product page")
        key = (s.get("company"), s.get("keyword"), s.get("role"), url, (s.get("chip_label") or "").strip())
        if key in seen:
            errors.append(f"{where}: duplicate row")
        seen.add(key)
        per_pair.setdefault((s.get("company"), s.get("keyword")), []).append(s)
        if s.get("chip_label") and s.get("company") != "Sayurbox":
            warnings.append(f"{where}: chip_label is only used on Sayurbox")
        band = spec_band(specs.get(s.get("keyword")))
        tile = tiles.get(strip_query(url))
        if tile is None:
            warnings.append(f"{where}: not in this week's search results (fine for a kept pin; check it is still the best fit)")
        else:
            t = tile[1]
            fit = size_fit(*parse_size_range(s["chip_label"]), band) if s.get("chip_label") and parse_size_range(s["chip_label"]) \
                else tile_fit(t.get("pack_options"), band)
            if fit is False:
                warnings.append(f"{where}: size outside the spec band ({s.get('chip_label') or t.get('pack_options')})")
            if t.get("in_stock") == "N":
                warnings.append(f"{where}: the tile shows out of stock")
            if s.get("role") == "economy" and not is_economy(t.get("name", ""), s.get("chip_label", "")):
                warnings.append(f"{where}: role economy, but neither the name nor the chip says Ekonomis, Value or Hemat")
    for (company, keyword), rows in per_pair.items():
        roles = [r.get("role") for r in rows]
        if roles.count("primary") > 1:
            errors.append(f"{company} / {keyword}: more than one primary")
        if roles.count("primary") == 0:
            warnings.append(f"{company} / {keyword}: no primary (backups and economy items without a primary)")
        if roles.count("backup") > MAX_BACKUPS:
            errors.append(f"{company} / {keyword}: more than {MAX_BACKUPS} backups")
    return errors, warnings


# ---------------------------------------------------------------- confirm.md
def pin_key(r):
    return (r["company"], r["keyword"], r["role"], r["product_url"], (r.get("chip_label") or "").strip())


def changes(proposed, tracked):
    """Added and removed pins, only for the (company, keyword) pairs being refreshed."""
    pairs = {(r["company"], r["keyword"]) for r in proposed}
    old = {pin_key(r): r for r in tracked if (r["company"], r["keyword"]) in pairs}
    new = {pin_key(r): r for r in proposed}
    return [new[k] for k in new if k not in old], [old[k] for k in old if k not in new]


def confirm_md(run, specs=None, tracked=None, warnings=()):
    run = Path(run)
    specs = specs if specs is not None else kvi_specs()
    tracked = tracked if tracked is not None else read_csv(TRACKED_SKUS)
    _, status, _ = load(run)
    proposed = read_csv(run_file(run, "proposed_pins.csv"))
    selections = {(s["company"], s["keyword"], s["role"], strip_query(s["product_url"])): s
                  for s in read_csv(run_file(run, "selections.csv"))}
    rows = {(r["company"], r["keyword"], r["capture_ref"]): r for r in read_csv(run_file(run, "extracted_prices.csv"))
            if r.get("source") == "product-page"}
    problems = json.loads((run_file(run, "read_problems.json")).read_text()) if (run_file(run, "read_problems.json")).exists() else []
    lines = [f"# Confirm the pins: {run.name}", "",
             "Nothing is written until the user confirms. Then: `python3 scripts/pipeline/weekly_run.py --run <run> --confirmed`.", "",
             "| Keyword | Spec | Site | Role | Item [chip] | Pack | Price | Unit price | Reason |",
             "|---|---|---|---|---|---|---|---|---|"]
    band_warnings, last_keyword = [], None
    for p in sorted(proposed, key=lambda r: (list(specs).index(r["keyword"]) if r["keyword"] in specs else 99,
                                             SITES.index(r["company"]) if r["company"] in SITES else 9, ROLES.index(r["role"]))):
        s = selections.get((p["company"], p["keyword"], p["role"], p["product_url"]), {})
        row = rows.get((p["company"], p["keyword"], p["product_url"]), {})
        value = float(p["pack_size_value"])
        price = float(row["price_final"]) if row.get("price_final") else None
        unit = unit_price(price, value, p["pack_size_unit"]) if price else None
        chip = f" [{p['chip_label']}]" if p.get("chip_label") else ""
        gated = f" (gated {float(row['gated_price']):,.0f})" if row.get("gated_price") else ""
        spec = (s.get("spec") or specs.get(p["keyword"], "")) if p["keyword"] != last_keyword else ""
        last_keyword = p["keyword"]
        lines.append(f"| {p['keyword']} | {spec} | {p['company']} | {p['role']} | "
                     f"{p['sku_name']}{chip} | {value:g} {p['pack_size_unit']} | {f'{price:,.0f}' if price else '-'}{gated} | "
                     f"{f'{unit[0]:,.0f} {unit[1]}' if unit else '-'} | {s.get('selection_reason', '')} |")
        band = spec_band(specs.get(p["keyword"]))
        fit = size_fit(value, value, p["pack_size_unit"], band or typical_band(proposed, p["keyword"]))
        if fit is False:
            where = "the spec's size band" if band else "half to twice the primaries' typical size (the spec names no size)"
            band_warnings.append(f"{p['company']} / {p['keyword']} / {p['role']}: {value:g} {p['pack_size_unit']} is outside {where}")
    pairs = {(p["company"], p["keyword"]) for p in proposed if p["role"] == "primary"}
    refreshed = {p["keyword"] for p in proposed}
    gaps = [f"{site} / {k}" for k in specs if k in refreshed for site in SITES if (site, k) not in pairs]
    added, removed = changes(proposed, tracked)
    flagged = [f"{site}: {f['type']} {f.get('keyword', '')} ({f['detail']})"
               for site, info in status.items() for f in info.get("failures", [])]
    for title, items in [("No primary (gaps)", gaps), ("Problems when reading pages (left out)", problems),
                         ("Size-band warnings", band_warnings), ("Selection warnings", list(warnings)),
                         ("Capture problems", flagged)]:
        lines += ["", f"## {title}"] + ([f"- {i}" for i in items] or ["- none"])
    lines += ["", "## Changes against the current pins"]
    lines += [f"- added: {r['company']} / {r['keyword']} / {r['role']}: {r['sku_name']}" + (f" [{r['chip_label']}]" if r.get("chip_label") else "")
              for r in added] or []
    lines += [f"- removed: {r['company']} / {r['keyword']} / {r['role']}: {r['sku_name']}" + (f" [{r['chip_label']}]" if r.get("chip_label") else "")
              for r in removed] or []
    if not (added or removed):
        lines.append("- none: the proposed pins match the current ones")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- CLI
def main():
    if len(sys.argv) != 3 or sys.argv[1] not in ("candidates", "validate", "confirm"):
        sys.exit(__doc__)
    cmd, run = sys.argv[1], Path(sys.argv[2])
    if cmd == "candidates":
        save(run_file(run, "candidates.md"), candidates_md(run), encoding="utf-8")
        print(f"wrote {run_file(run, 'candidates.md')}")
    elif cmd == "validate":
        errors, warnings = validate(read_csv(run_file(run, "selections.csv")), kvi_specs(), load(run)[0])
        for e in errors:
            print("ERROR", e)
        for w in warnings:
            print("WARN ", w)
        sys.exit(1 if errors else 0)
    else:
        _, warnings = validate(read_csv(run_file(run, "selections.csv")), kvi_specs(), load(run)[0])
        save(run_file(run, "confirm.md"), confirm_md(run, warnings=warnings), encoding="utf-8")
        print(f"wrote {run_file(run, 'confirm.md')}")


if __name__ == "__main__":
    main()
