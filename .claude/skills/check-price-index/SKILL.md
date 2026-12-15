---
name: check-price-index
description: Benchmark Sayurbox's prices on key value items (KVIs) against competitors (Segari, Astro) and compute a price index. Use when the user asks for a price check, price index, KVI benchmark or competitor price comparison, daily or weekly. Daily mode re-reads the pinned items; weekly mode searches every site and refreshes the pins.
---

# Check Price Index

Compare Sayurbox with competitors on key value items (KVIs), like for like, on a unit price (per 100 g, per piece).

**Price index = Sayurbox's lowest unit price / lowest competitor unit price x 100.** Below 100 means Sayurbox is cheaper. Economy items count on both sides; the report also shows the index on regular items only. Where a promo needs a minimum basket (a gated price), the index the report and dashboard lead with uses that price, on both sides; the everyday index is shown next to it as "without gated promos". To include Sayurbox in "lowest" (the index is then never below 100), pass `--include-us-in-lowest` to `compute_index.py` and say so in the report.

## Rules that always apply
1. **Never log in, or set, change or enter an address, postcode or password.** Prices depend on the delivery address, and the user has set the same one on every site in their own Chrome. If a site shows a login prompt, a CAPTCHA or a different location, or its location cannot be verified, stop for that site and tell the user.
2. **Never guess or retype a number.** Leave a missing price or size blank with a note; the scripts do all arithmetic and every number in the report. A plausible wrong number is worse than a gap.
3. **Never write the pins without the user's confirmation.** `knowledge/config/tracked_skus.csv` decides what every later run compares. Claude Code asks the user before any command that writes them.
4. **Compare like for like:** same variant, cut and pack-size band (`knowledge/rules/selection_rules.md`). Different items give an index that looks right and is wrong.
5. **Never build or edit a site extractor yourself.** A broken one is repaired only by the `site-extractor` agent, budgeted and logged (`workflows/daily.md`, "Repairing a site"), and a new site gets one only when the user asks, so an unreviewed parser never enters the daily path.
6. **Write only to this run's folder,** `projects/check-price-index/runs/<run_id>/`. Later runs read earlier folders for the drift check.

## Modes
| Mode | When | Follow |
|---|---|---|
| **daily** | the default when `tracked_skus.csv` has rows | `workflows/daily.md` |
| **weekly** | the user asks for it, or a company and keyword has no pin | `workflows/weekly.md` |

Use the mode the user names. Either mode can be limited to named keywords. If a site has to be read by hand because a script cannot, follow `workflows/fallback.md`.

## Start every run
1. State back in two or three lines: competitors, number of keywords, date, mode.
2. The scripts need the debugging Chrome on port 9222 (docs/OPERATING.md, Setup). If one cannot connect, tell the user and stop.
3. `daily_run.py` and `weekly_run.py` create the run folder and print `RUN_ID` and `RUN_DIR`; call them `$RUN_ID` and `$RUN`.

## End every run
`daily_run.py` and `weekly_run.py` do steps 1 and 2 themselves. After a stop, run them by hand and log each with `python3 scripts/tools/log_stage.py $RUN <compute|report> - - start|end`.
1. **Compute:** `python3 scripts/pipeline/compute_index.py $RUN/extracted_prices.csv --out $RUN/comparison.csv` (the own company, Sayurbox, comes from `knowledge/config/competitors.md`). Resolve any warning other than "no selected Sayurbox item" before reporting: fix the pack size in the CSV, or exclude the keyword. Options: `--weight-basis 1000` (per kg), `--volume-basis`, `--include-us-in-lowest`, `--exclude-economy` (regular items only, both sides).
2. **Report:** `python3 scripts/pipeline/build_report.py $RUN` writes `$RUN/report.md`.
3. **Lead:** add the lead under the title, following "The lead" in `knowledge/rules/report_template.md`.
4. **Dashboard:** `python3 scripts/tools/build_dashboard.py --load $RUN`. It adds the run to `history.db` and rebuilds `projects/check-price-index/dashboard.html`. The drivers already do this when they finish. The lead stays in `report.md`; the dashboard does not show it (its summary is built from the numbers).
5. **Deliver** `report.md` with `extracted_prices.csv` and `comparison.csv`, and point to the dashboard.

## Which file to read, and when
Read a file only at the step that needs it.

| Step | Read |
|---|---|
| Choosing items (weekly) | `knowledge/rules/selection_rules.md`, `knowledge/config/kvi_list.md` |
| Writing the lead | `knowledge/rules/report_template.md` |
| Filling `extracted_prices.csv` by hand | `knowledge/rules/extraction_schema.md` |
| How a site's search or product page behaves | `knowledge/sites/<site>.md`, section "Current behavior" |
| Repairing a site (daily or weekly) | `workflows/daily.md`, "Repairing a site" |
| Which sites are compared, and the own company | `knowledge/config/competitors.md` |
