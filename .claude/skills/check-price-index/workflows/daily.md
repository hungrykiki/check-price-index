# Daily mode: re-read the pinned items

Reads only the pinned products in `knowledge/config/tracked_skus.csv` (per company and keyword: a primary, up to 2 backups, and an economy item where the site has one). No search, no selection. Scripted sites: **Segari, Sayurbox, Astro**.

## 1. Run
```
python3 scripts/pipeline/daily_run.py [--keywords telur "cabe merah"]
```
It creates the run folder, then collects, runs the QA checks, computes the index and builds the report, logging each stage.

- **Exit 0:** read `report.md`, add the lead (SKILL.md, "End every run", step 3), refresh the dashboard (step 4), and pass on the notes it prints (for example an economy item that could not be read).
- **Exit 3:** it stopped because a decision is needed: QA is not `pass` (including a site whose delivery location could not be verified), a pair is in `fallback_pairs`, or `compute_index` printed a warning other than "no selected Sayurbox item". Go to step 2 below, then finish with SKILL.md, "End every run".
- **Any other exit code:** a stage crashed. Show the error to the user.

To run a stage on its own:
```
python3 scripts/pipeline/collect_pinned.py $RUN --sites Segari Sayurbox Astro [--keywords ...] [--expect "Company=text"]
python3 scripts/pipeline/qa_checks.py      $RUN --sites Segari Sayurbox Astro [--keywords ...] [--accept-location Company]
```
The collector runs the sites in parallel inside one process. Never run two collectors on the same run folder at once: they share one status file.

## 2. Act on the QA result
Read `$RUN/2_qa/qa_report.json` and act per site:
- `pass`: continue.
- `layout`: repair the site in `REPAIR-EXTRACT` mode ("Repairing a site" below). If the repair is not accepted, read that site by hand (`workflows/fallback.md`, "Daily").
- `blocked` (login prompt, CAPTCHA, block or wrong location): stop for that site and tell the user. Do not retry or work around it.
- `unverified` (the delivery location could not be read, or it changed since the last accepted reading): stop, show the user the old and the new text, and ask whether that site's address is right. Prices depend on it. If they confirm it, re-run QA with `--accept-location <Company>` (or `daily_run.py --accept-location <Company>`); the report then lists the site as accepted, and later runs compare with the new reading. If they do not, treat it as `blocked`.
- `drift`: tell the user and ask before continuing.
- `build` (no extractor yet): do not build one. Tell the user and read that site by hand (`workflows/fallback.md`, "Daily").

For each pair in `fallback_pairs`: if the reason is `no_url` or there is no pinned row, run that pair in weekly mode. For any other reason, read it by hand from step 3 of `workflows/fallback.md`, "Daily"; the script already tried the primary and every backup by URL.

## Repairing a site (both modes)
Repairs are expensive: the agent runs on the most capable model. Every call is budgeted and logged:
1. `python3 scripts/tools/log_repair.py check <Company>`. Exit code 4 means the site already had 2 repairs this week: do not call the agent; tell the user and read the site by hand (`workflows/fallback.md`).
2. `python3 scripts/tools/log_repair.py start $RUN <Company>`.
3. Call the `site-extractor` agent with the site, the mode (`REPAIR-EXTRACT` for product pages, `REPAIR-SEARCH` for the weekly search), the run folder and the failure.
4. Check its work yourself, whatever it reports: re-run the collector and QA for that site (daily), or `python3 scripts/tools/test_search.py <Company> --known-answer` and the capture for the failed keywords (weekly).
5. `python3 scripts/tools/log_repair.py finish $RUN <Company> --mode <repair-extract|repair-search> --failure "<the failure>" --attempts <N> --outcome <accepted|rolled_back|not_a_layout_change|stopped> [--tokens <N>]`, copying the agent's closing MODE, OUTCOME and ATTEMPTS lines. Pass `--tokens` when the agent's result reports its usage. If your own check in step 4 failed, the outcome is `rolled_back`: restore the backup the agent made.

## What the collector checks
- **Location**, once per site, on a page that shows it, with one reload if the header is slow. With an expected label in `knowledge/config/local_settings.json`, the location must contain it: a mismatch is `blocked`. Without one, it must read the same as the last accepted reading in an earlier run (delivery-time words such as "Besok" or "10 - 30 Menit Tiba" are ignored): a change is `unverified`; the first reading passes, is recorded, and is listed under "Delivery location recorded for the first time". A location that cannot be read is `unverified`. `--expect "Company=text"` sets a label for one run.
- **The pin chain:** the primary first, then the backups. A page is accepted only if its name matches the pin, the pinned chip is the selected one, and the pinned pack size lies inside the size the page states. Otherwise it is a `mismatch` and the next pin is tried.
- **Economy pins** are read on every run with no backup; one that cannot be read is only a warning.
- **Retries:** a page load or an empty read is retried once.
- **Gated promos:** the promo price goes to `gated_price` and the everyday list price stays in `price_final`.

Confidence: `high` = size verified from the page; `medium` = a backup was used, or the page states no size; `low` = the two price reads disagree, or a backup whose size could not be verified.
