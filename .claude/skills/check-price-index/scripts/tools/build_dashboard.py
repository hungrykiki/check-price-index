#!/usr/bin/env python3
"""Build projects/check-price-index/dashboard.html: the KVI price index as a WBR table, from history.db.

  build_dashboard.py                   rebuild the page from history.db
  build_dashboard.py --load <run>      add or refresh one run in history.db, then rebuild the page
                                       (run at the end of every run)
  build_dashboard.py --rebuild-history reload history.db from every run folder, then rebuild the page

Columns are days from SHOW_FROM: each keyword's latest reading that day from complete runs (all three sites read),
recomputed with today's rules, so a rule
change applies to the whole history. The page rolls days up to ISO weeks itself. Runs before EARLY_BEFORE came from
an earlier version of the tool and are tagged on the page. No model involved.
"""
import argparse
import copy
import datetime
import hashlib
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import history
from lib.config import own_company
from lib.kvi import read_kvi_list
from lib.schema import KVI_LIST, RUNS_DIR
from pipeline.compute_index import build_items, index_keyword, is_economy, regular_index, shopper_price

TEMPLATE = Path(__file__).resolve().parents[1] / "dashboard" / "template.html"
OUT = RUNS_DIR.parent / "dashboard.html"
EARLY_BEFORE = "2026-10-05"           # runs before this were collected by an earlier version of the tool
SHOW_FROM = "2026-10-09"              # the page starts here: earlier runs used a different KVI list (history.db keeps them;
                                      # set to "" or pass --since to show them again)
DETAIL_DAYS = 90                      # item detail is kept for the last 90 days (and for each week's and month's readings)
HISTORY_MONTHS = 13                   # the page carries this many calendar months, the latest included: the most any view
                                      # shows (12 months in the WBR) plus one, so the first month still has its change.
                                      # history.db and the run folders keep everything.
OUR_COMPANY = own_company()           # knowledge/config/competitors.md


def kvi_table(path=KVI_LIST):
    """{KVI id: {category (the department), group (the CDT group), unit, spec}}, in table order."""
    return {k: {"category": v["department"], "group": v["group"], "unit": v["unit"], "spec": v["spec"]}
            for k, v in read_kvi_list(path).items()}


def num(value):
    try:
        return float(value) if value not in (None, "") else None
    except ValueError:
        return None


def tier_index(items, economy):
    """Our cheapest item of a tier (regular or economy) against the cheapest competitor item of the same tier."""
    ours = [i for i in items if i["site"] == OUR_COMPANY and i["economy"] == economy]
    theirs = [i for i in items if i["site"] != OUR_COMPANY and i["economy"] == economy]
    if not ours or not theirs:
        return None
    return round(min(i["unit"] for i in ours) / min(i["unit"] for i in theirs) * 100, 1)


def gated_tier_index(items, economy):
    """tier_index at the price a shopper pays with gated promos (both sides), or None when either side has no item
    of the tier or the keyword mixes unit classes."""
    if len({i["unit_class"] for i in items}) > 1:
        return None
    ours = [i for i in items if i["company"] == OUR_COMPANY and is_economy(i) == economy]
    theirs = [i for i in items if i["company"] != OUR_COMPANY and is_economy(i) == economy]
    if not ours or not theirs:
        return None
    return round(min(map(shopper_price, ours)) / min(map(shopper_price, theirs)) * 100, 1)


def keyword_data(rows):
    """{keyword: index, regular, economy and gated indexes (all items and per tier), and every item with its unit price} for one run."""
    source = {(r["company"], r["keyword"].strip(), r["sku_name"], r.get("chip_label") or ""): r for r in rows}
    warnings, by_keyword = [], {}
    for item in build_items(rows, 100, 100, warnings):
        by_keyword.setdefault(item["keyword"].strip(), []).append(item)
    out = {}
    for keyword, items in by_keyword.items():
        regular = regular_index(copy.deepcopy(items), OUR_COMPANY, False)
        gated_regular, gated_economy = gated_tier_index(items, False), gated_tier_index(items, True)
        computed, _ = index_keyword(keyword, items, OUR_COMPANY, False, warnings)
        indexed = next((i for i in computed if i["price_index"] != ""), None)
        cells = []
        for i in computed:
            src = source.get((i["company"], keyword, i["sku_name"], i.get("chip_label") or ""), {})
            notes = (src.get("notes") or "").lower()
            cells.append({
                "site": i["company"], "name": i["sku_name"], "chip": i.get("chip_label") or "",
                "pack": f"{num(src.get('pack_size_value')):g} {src.get('pack_size_unit', '')}" if num(src.get("pack_size_value")) else (src.get("pack_size_raw") or ""),
                "price": round(float(i["price_final"])), "list": num(i.get("price_list")), "gated": num(i.get("gated_price")),
                "gate": i.get("gate_condition") or "", "unit": round(i["unit_price"], 1), "economy": is_economy(i),
                "backup": "backup used" in notes or "pinned backup" in (src.get("selection_reason") or ""),
                "confidence": (src.get("confidence") or "").lower(), "url": src.get("capture_ref") or ""})
        out[keyword] = {"index": indexed["price_index"] if indexed else None, "regular": regular[0] if regular else None,
                        "economy": tier_index(cells, True),
                        "gated": num(indexed.get("price_index_with_gates")) if indexed else None,
                        "gated_regular": gated_regular, "gated_economy": gated_economy,
                        "unit_label": computed[0]["unit_label"] if computed else "", "items": cells}
    return out


def coverage(items, economy, missed):
    """What a cell can show when there is no index, for one keyword (economy None = both tiers):
    ok (both sides have an item), gap (competitors do, we have no comparable item), nodata (we tried and failed to
    read ours this run), nocomp (we do, no competitor does), none (nobody does)."""
    ours = [i for i in items if i["site"] == OUR_COMPANY and (economy is None or i["economy"] == economy)]
    theirs = [i for i in items if i["site"] != OUR_COMPANY and (economy is None or i["economy"] == economy)]
    if ours and theirs:
        return "ok"
    if theirs:
        return "nodata" if missed else "gap"
    return "nocomp" if ours else ("nodata" if missed else "none")


def add_coverage(keywords, kvi, misses):
    """Give every KVI an entry with its status, overall and per tier, even when the run has no rows for it."""
    for k in list(kvi) + [k for k in keywords if k not in kvi]:
        entry = keywords.setdefault(k, {"index": None, "regular": None, "economy": None, "gated": None,
                                    "gated_regular": None, "gated_economy": None, "unit_label": "", "items": []})
        regular_miss = misses.get((OUR_COMPANY, k, "regular"))
        economy_miss = misses.get((OUR_COMPANY, k, "economy"))
        entry["status"] = coverage(entry["items"], None, regular_miss)
        entry["reg_status"] = coverage(entry["items"], False, regular_miss)
        entry["eco_status"] = coverage(entry["items"], True, economy_miss)
        entry["miss"] = regular_miss or ""
        entry["eco_miss"] = economy_miss or ""
    return keywords


def history_start(last_date, months=HISTORY_MONTHS):
    """The first day the page carries: the 1st of the month `months - 1` before the month of `last_date`."""
    y, m = int(last_date[:4]), int(last_date[5:7]) - (months - 1)
    while m < 1:
        y, m = y - 1, m + 12
    return f"{y:04d}-{m:02d}-01"


def dashboard_data(conn, kvi, since=SHOW_FROM, months=HISTORY_MONTHS):
    """One column per day: each keyword's latest reading that day, from the day's complete runs (a weekly run
    limited to some keywords does not blank the others). "unverified": the sites whose delivery location a run used
    that day could not be verified."""
    by_day = {}
    for run in history.runs(conn, complete_only=True):
        if run["date"] >= (since or ""):
            by_day.setdefault(run["date"], []).append(run)
    if by_day and months:                                             # the page carries the last `months` calendar months
        start = history_start(max(by_day), months)
        by_day = {d: r for d, r in by_day.items() if d >= start}
    days = []
    for date in sorted(by_day):
        keywords, unverified = {}, set()
        for run in by_day[date]:                                       # in run order: later runs win
            read = add_coverage(keyword_data(history.run_rows(conn, run["run"])), kvi, history.misses(conn, run["run"]))
            unverified |= set(history.unverified(conn, run["run"]))
            for k, v in read.items():
                if v["status"] != "none" or k not in keywords:
                    keywords[k] = v
        last = by_day[date][-1]
        days.append({"date": date, "run": last["run"], "mode": last["mode"], "unverified": sorted(unverified), "keywords": keywords})
    return {"kvi": kvi, "days": days, "early_before": EARLY_BEFORE, "built_at": time.strftime("%d %b %Y %H:%M")}


def item_key(i):
    return f"{i['site']}|{i['name']}|{i['chip']}|{i['pack']}"


def cheapest_text(items):
    c = min(items, key=lambda i: i["unit"], default=None)
    return f"{c['site']} {c['name']}{' [' + c['chip'] + ']' if c['chip'] else ''}, {c['pack']}, Rp {c['unit']:,.0f} per unit" if c else ""


def summarize(entry):
    """What the page needs about a keyword without its item detail: the flags, the item-set signature (to spot a
    change of item) and the cheapest competitor item per tier (for the gap note)."""
    items = entry["items"]
    entry["sig"] = hashlib.md5("\n".join(sorted(map(item_key, items))).encode()).hexdigest()[:10] if items else ""
    entry["weak"] = "; ".join(f"{i['site']} {i['name']}" for i in items if i["backup"] or i["confidence"] == "low")
    entry["gate_note"] = "; ".join(f"{i['site']} {i['name']} at Rp {i['gated']:,.0f} ({i['gate']})" for i in items if i["gated"] is not None)
    theirs = [i for i in items if i["site"] != OUR_COMPANY]
    entry["cheap"] = {"all": cheapest_text(theirs), "reg": cheapest_text([i for i in theirs if not i["economy"]]),
                      "eco": cheapest_text([i for i in theirs if i["economy"]])}


def kept_detail(days, detail_days=DETAIL_DAYS):
    """{(date, keyword)} whose items stay on the page: every keyword of the last `detail_days` days, and the reading
    each week and month column uses (a keyword's last day with data in that period)."""
    if not days:
        return set()
    last = datetime.date.fromisoformat(days[-1]["date"])
    keep = {(d["date"], k) for d in days for k in d["keywords"]
            if (last - datetime.date.fromisoformat(d["date"])).days < detail_days}
    for period in (lambda s: datetime.date.fromisoformat(s).isocalendar()[:2], lambda s: s[:7]):
        latest = {}
        for d in days:
            for k, v in d["keywords"].items():
                if v.get("status") != "none":
                    latest[(period(d["date"]), k)] = d["date"]
        keep |= {(date, k) for (_, k), date in latest.items()}
    return keep


def compact(data, detail_days=DETAIL_DAYS):
    """A leaner page: each item's name, link and pack once in a catalog, each day referring to it; item detail kept
    only where the page uses it (kept_detail). Keyword numbers, statuses and flags stay for every day."""
    catalog, gates, notes, keep = {}, {}, {}, kept_detail(data["days"], detail_days)
    note = lambda text: notes.setdefault(text, len(notes)) if text else None     # each distinct note stored once
    for d in data["days"]:
        detail = False
        for k, entry in d["keywords"].items():
            summarize(entry)
            entry["weak"], entry["gate_note"] = note(entry["weak"]), note(entry["gate_note"])
            entry["cheap"] = {t: note(v) for t, v in entry["cheap"].items()}
            if (d["date"], k) in keep and entry["items"]:
                detail = True
                entry["items"] = [[catalog.setdefault((i["site"], i["name"], i["chip"], i["pack"], i["url"], int(i["economy"])), len(catalog)),
                                   i["price"], i["list"], i["gated"], i["unit"], int(i["backup"]), i["confidence"],
                                   gates.setdefault(i["gate"], len(gates)) if i["gate"] else None] for i in entry["items"]]
            else:
                entry["items"] = []
        d["detail"] = detail
    data["catalog"] = [list(c) for c in sorted(catalog, key=catalog.get)]
    data["gates"] = sorted(gates, key=gates.get)
    data["notes"] = sorted(notes, key=notes.get)
    data["detail_days"] = detail_days
    return data


def render(data, template=TEMPLATE):
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    page = template.read_text(encoding="utf-8").replace("__DATA__", payload, 1)
    cut = page.index("</style>") + len("</style>")            # title, fonts and styles go in <head>
    return ("<!doctype html>\n<html lang=\"en\"><head><meta charset=\"utf-8\">\n"
            "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n"
            + page[:cut] + "\n</head><body>\n" + page[cut:] + "\n</body></html>\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--load", metavar="RUN", help="add or refresh this run folder in history.db first")
    ap.add_argument("--rebuild-history", action="store_true", help="reload history.db from every run folder first")
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--since", default=SHOW_FROM, help=f"first date shown (default {SHOW_FROM}; '' shows every run)")
    args = ap.parse_args()
    conn = history.connect()
    if args.rebuild_history:
        loaded, empty = history.rebuild(conn)
        print(f"history.db: {loaded} runs loaded, {empty} without selected rows")
    if args.load:
        run = history.load_run(conn, args.load)
        print(f"history.db: {Path(args.load).name} " + ("loaded" + ("" if run["complete"] else " (not complete: not shown)") if run else "has no selected rows"))
    data = compact(dashboard_data(conn, kvi_table(), args.since))
    Path(args.out).write_text(render(data), encoding="utf-8")
    print(f"dashboard: {args.out} ({len(data['days'])} days)")


if __name__ == "__main__":
    main()
