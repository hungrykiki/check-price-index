#!/usr/bin/env python3
"""Write the synthetic demo runs in demo/runs/: 21 daily runs, three full weeks (Monday 23 Nov to Sunday 13 Dec 2026),
9 KVIs, Sayurbox, Segari and Astro.

Every price, item name and link is made up. The prices sit in a plausible range for Indonesian grocery apps, so the
report and dashboard look like a real run, but no site was read. Item names end in "(demo)" and links point to
example.com. The runs have the same files and columns the daily collector writes, so the real pipeline reads them
unchanged.

Seeded, so re-running writes the same files. Usage: python3 demo/generate.py
"""
import datetime
import json
import random
import re
import shutil
import sys
from pathlib import Path

DEMO_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(DEMO_DIR.parent / ".claude" / "skills" / "check-price-index" / "scripts"))
from lib.schema import EXTRACT_COLUMNS, run_file, save, write_csv  # noqa: E402

RUNS = DEMO_DIR / "runs"
FIRST_DAY = datetime.date(2026, 11, 23)       # a Monday: the period is three full ISO weeks
DAYS = 21
SITES = ("Sayurbox", "Segari", "Astro")
LOCATION = "demo address (synthetic)"

# (KVI, site, role, item name, pack value, pack unit, base price in Rp, daily drift)
# role: primary, economy (an economy-grade item that counts in the index), backup (used when the primary is sold out)
ITEMS = [
    ("beras", "Sayurbox", "primary", "Beras Putih Premium 5 kg (demo)", 5000, "g", 74900, 0),
    ("beras", "Segari", "primary", "Beras Putih Pulen 5 kg (demo)", 5000, "g", 73500, 0),
    ("beras", "Segari", "economy", "Beras Hemat Ekonomis 5 kg (demo)", 5000, "g", 62900, 0),
    ("beras", "Astro", "primary", "Beras Putih Wangi 5 kg (demo)", 5000, "g", 76500, 0),
    ("telur", "Sayurbox", "primary", "Telur Ayam Negeri 10 butir (demo)", 10, "pcs", 26500, 0),
    ("telur", "Segari", "primary", "Telur Ayam Negeri isi 10 (demo)", 10, "pcs", 27900, 0),
    ("telur", "Astro", "primary", "Telur Ayam Negeri 10 pcs (demo)", 10, "pcs", 27200, 0),
    ("dada ayam", "Sayurbox", "primary", "Dada Ayam Boneless 500 g (demo)", 500, "g", 39500, 0),
    ("dada ayam", "Sayurbox", "economy", "Dada Ayam Boneless Hemat 500 g (demo)", 500, "g", 34900, 0),
    ("dada ayam", "Segari", "primary", "Fillet Dada Ayam 500 g (demo)", 500, "g", 41500, 0),
    ("dada ayam", "Astro", "primary", "Dada Ayam Fillet Segar 500 g (demo)", 500, "g", 40900, 0),
    ("tempe", "Sayurbox", "primary", "Tempe Papan 300 g (demo)", 300, "g", 7500, 0),
    ("tempe", "Segari", "primary", "Tempe Kedelai 300 g (demo)", 300, "g", 6900, 0),
    ("tempe", "Astro", "primary", "Tempe Bungkus 300 g (demo)", 300, "g", 7900, 0),
    ("cabe merah", "Sayurbox", "primary", "Cabai Merah Keriting 250 g (demo)", 250, "g", 16900, 0.012),
    ("cabe merah", "Sayurbox", "backup", "Cabai Merah Keriting 200 g (demo)", 200, "g", 14500, 0.012),
    ("cabe merah", "Segari", "primary", "Cabe Merah Keriting 250 g (demo)", 250, "g", 15900, 0.015),
    ("cabe merah", "Astro", "primary", "Cabai Keriting Merah 250 g (demo)", 250, "g", 17500, 0.015),
    ("bawang merah", "Sayurbox", "primary", "Bawang Merah 200 g (demo)", 200, "g", 11900, 0),
    ("bawang merah", "Segari", "primary", "Bawang Merah Lokal 200 g (demo)", 200, "g", 10900, 0),
    ("bawang merah", "Astro", "primary", "Bawang Merah Super 200 g (demo)", 200, "g", 12500, 0),
    # bawang putih: Segari cuts its price about 1% a day while ours stays flat, so our index climbs over the period
    ("bawang putih", "Sayurbox", "primary", "Bawang Putih Kating 200 g (demo)", 200, "g", 9500, 0),
    ("bawang putih", "Segari", "primary", "Bawang Putih Lokal 200 g (demo)", 200, "g", 9900, -0.012),
    ("bawang putih", "Astro", "primary", "Bawang Putih Super 200 g (demo)", 200, "g", 10500, 0),
    ("tomat", "Sayurbox", "primary", "Tomat Merah 500 g (demo)", 500, "g", 9900, 0),
    ("tomat", "Segari", "primary", "Tomat Segar 500 g (demo)", 500, "g", 10500, 0),
    ("tomat", "Astro", "primary", "Tomat Merah Lokal 500 g (demo)", 500, "g", 11200, 0),
    ("pisang", "Sayurbox", "primary", "Pisang Cavendish 1 kg (demo)", 1000, "g", 24900, 0),
    ("pisang", "Segari", "primary", "Pisang Cavendish 1 kg (demo)", 1000, "g", 23500, 0),
    ("pisang", "Astro", "primary", "Pisang Ambon 1 kg (demo)", 1000, "g", 21900, 0),
]

# The cases the demo shows, by day number (0 = Mon 23 Nov, 20 = Sun 13 Dec)
SOLD_OUT_FROM = 17                         # Sayurbox's usual cabe merah is sold out from 10 Dec: the backup is used
GATED_FROM = 8                             # Segari's telur min-spend promo runs from 1 Dec
DISCOUNT_DAYS = range(11, 15)              # Astro dada ayam 15% off, 4 to 7 Dec
ASTRO_TOMAT_SOLD_OUT = 20                  # Astro's tomat is sold out on 13 Dec, with no backup: a failed read


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower().replace("(demo)", "")).strip("-")


def price(rng, base, drift, day):
    """A small random walk around the base price (plus the KVI's drift), rounded to Rp 100."""
    return int(round(base * (1 + drift * day) * (1 + rng.uniform(-0.02, 0.02)), -2))


def row(date, kvi, site, role, name, value, unit, price_final):
    r = dict.fromkeys(EXTRACT_COLUMNS, "")
    r.update(run_date=date, company=site, keyword=kvi, sponsored="N", sku_name=name,
             subvariant="economy" if role == "economy" else "", pack_size_raw=f"{value:g} {unit}",
             pack_size_value=str(value), pack_size_unit=unit, price_final=str(price_final), promo_flag="N",
             in_stock="Y", capture_ref=f"https://example.com/demo/{site.lower()}/{slug(name)}",
             selected="Y", selection_reason=f"pinned {role}", confidence="high",
             notes="synthetic demo row", source="demo")
    return r


def day_rows(rng, day):
    date = (FIRST_DAY + datetime.timedelta(days=day)).isoformat()
    rows, failures = [], []
    for kvi, site, role, name, value, unit, base, drift in ITEMS:
        p = price(rng, base, drift, day)                    # drawn for every item every day, so the walk is stable
        sold_out = kvi == "cabe merah" and site == "Sayurbox" and day >= SOLD_OUT_FROM
        if role == "backup" and not sold_out:
            continue
        if role == "primary" and sold_out:
            continue                                         # read the backup instead
        if (kvi, site) == ("tomat", "Astro") and day == ASTRO_TOMAT_SOLD_OUT:
            failures.append({"company": site, "keyword": kvi, "type": "out_of_stock", "detail": "page shows out of stock"})
            continue
        r = row(date, kvi, site, role, name, value, unit, p)
        if role == "backup":
            r.update(confidence="medium", notes="synthetic demo row; backup used (primary: out_of_stock)")
        if (kvi, site) == ("pisang", "Astro"):
            r.update(confidence="low", variant="ambon",
                     notes="synthetic demo row; fallback variety: the spec prefers cavendish, ambon accepted at low confidence")
        if (kvi, site) == ("telur", "Sayurbox"):
            r.update(gate_condition="per-order cap: Maks 5")
        if (kvi, site) == ("telur", "Segari") and day >= GATED_FROM:
            r.update(promo_flag="Y", promo_type="Gated (min spend)", price_list=str(p), gated_price="19900",
                     gate_condition="min spend Rp150.000; once per user per day", gate_min_spend="150000",
                     notes="synthetic demo row; gated promo, price_final is the everyday list price")
        if (kvi, site) == ("dada ayam", "Astro") and day in DISCOUNT_DAYS:
            r.update(promo_flag="Y", promo_type="Discount", price_list=str(p), price_final=str(int(round(p * 0.85, -2))))
        rows.append(r)
    sites = {s: {"ok": sum(r["company"] == s for r in rows), "failed": sum(f["company"] == s for f in failures),
                 "disagreements": 0, "seconds": 0, "location_text": LOCATION, "location_ok": True} for s in SITES}
    status = {"run_date": date, "rows": len(rows), "sites": sites, "failures": failures, "warnings": []}
    return date, rows, status


def main():
    RUNS.mkdir(parents=True, exist_ok=True)
    for old in RUNS.iterdir():                               # only this script's own run folders
        if old.is_dir() and re.fullmatch(r"\d{4}-\d{2}-\d{2}_\d+", old.name):
            shutil.rmtree(old)
    rng = random.Random(2026)
    for day in range(DAYS):
        date, rows, status = day_rows(rng, day)
        run = RUNS / f"{date}_1"
        write_csv(run_file(run, "extracted_prices.csv"), EXTRACT_COLUMNS, rows)
        save(run_file(run, "collect_status.json"), json.dumps(status, indent=2) + "\n")
    print(f"wrote {DAYS} demo runs to {RUNS}")


if __name__ == "__main__":
    main()
