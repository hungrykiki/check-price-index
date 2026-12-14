# Demo data (synthetic)

**Everything in this folder is made up.** No site was read to make it. The prices sit in a plausible range for Indonesian grocery apps so the report and dashboard look like a real run, but they are not real prices. Every item name ends in "(demo)" and every link points to example.com.

`runs/` holds 21 daily runs, three full weeks from Monday 23 Nov to Sunday 13 Dec 2026, for 9 KVIs on Sayurbox, Segari and Astro. They are in the same format the daily collector writes, so the real pipeline reads them unchanged. They show the cases a real run meets:
- **Economy items:** Segari's economy rice is the cheapest beras, so Sayurbox's index on all items is high while on regular items it is close to 100. Sayurbox's own economy chicken breast is the item its dada ayam index rests on.
- **Spend-gated promo:** from 1 Dec, Segari's eggs are cheaper with a minimum basket of Rp 150.000. The index counts that price.
- **Low-confidence match:** Astro's banana is ambon, not the cavendish the spec prefers.
- **Out of stock:**
  - Sayurbox's usual cabe merah is sold out from 10 Dec, so a backup item is used.
  - Astro's tomat is sold out on 13 Dec, which leaves Astro with no tomat price that day.
- **Discount:** Astro's chicken breast is 15% off from 4 to 7 Dec.
- **A trend:** Segari cuts its bawang putih price about 1% a day while Sayurbox's stays flat, so Sayurbox's index on bawang putih climbs from below 100 to well above it.

## Build the demo

From `.claude/skills/check-price-index/`:

```
python3 scripts/tools/demo.py
```

This writes `output/`, which is not in git:
- `runs/2026-12-13_1/report.md` is the report for the latest run.
- `dashboard.html` is built from all 21 runs.
- `history.db` is the demo's own price history.

The script never reads or writes `projects/` or the real `history.db`.

`python3 demo/generate.py`, run from the repository root, rewrites `runs/`. It is seeded, so it writes the same files each time.
