# Operating check-price-index

Compares Sayurbox's prices with Segari and Astro on key value items (KVIs: telur, ayam, cabe merah and so on) and reports a price index for each: below 100 means Sayurbox is cheaper than the cheapest competitor, above 100 means it is more expensive. It reads the sites in your own Chrome, so prices are for your delivery address.

Script commands below run from `.claude/skills/check-price-index/`; other paths are from the repository root.

## Try the demo first
`python3 scripts/tools/demo.py` builds a report and the dashboard from three weeks of synthetic runs, with no Chrome and no site. Open `demo/output/dashboard.html`. See [demo/README.md](../demo/README.md).

## Setup (once)
1. Start Chrome in its own profile with remote debugging:
   - macOS: `open -na "Google Chrome" --args --remote-debugging-port=9222 --user-data-dir=$HOME/chrome-bench`
   - Windows: `"C:\Program Files\Google\Chrome\Application\chrome.exe" --remote-debugging-port=9222 --user-data-dir=%USERPROFILE%\chrome-bench`
   - Linux: `google-chrome --remote-debugging-port=9222 --user-data-dir=$HOME/chrome-bench`
2. In that Chrome, log in to Sayurbox, Segari and Astro, and set the **same delivery address** on all three.
3. Install Python 3 and Playwright: `pip install -r requirements.txt`.
4. Install jq (macOS: `brew install jq`). The hook in `.claude/settings.json` uses it to ask you before any command that writes the pins; without jq it cannot tell which commands write the pins, so it asks before every shell command.

Keep that Chrome window open whenever you run a check.

**The delivery location.** The tool never asks for your address. Each run reads the delivery location each site shows and compares it with the last reading you accepted; the delivery time next to it ("Besok", "10 - 30 Menit Tiba") is ignored. The first run records it and lists it under "Delivery location recorded for the first time", in the terminal and in the report: check it once. After that, a site whose location changes stops the run and shows you the old and the new text. Optionally, set a label each site's location must contain: copy `knowledge/config/local_settings.example.json` to `knowledge/config/local_settings.json` (kept out of git) and fill in `expected_location`. Segari shows only the name of the saved address ("Rumah"), not the address itself, so if the address behind the same name changes, the check does not catch it.

## Run it
Start Claude Code from the repository root, then type one of:

```
/check-price-index daily
/check-price-index weekly
Run the daily check for Segari on telur and bawang merah only
```

**Daily** (about a minute): re-reads the items chosen in the last weekly run and writes the report. Run it whenever you want today's prices.

**Weekly** (a few minutes plus your review): searches every site again and proposes which item to compare on each site.
1. Claude chooses the items, then shows you a table of the proposed items and what changed since last week.
2. **Confirm or ask for changes.** Nothing is saved until you confirm, and Claude Code asks you once more before saving.

Run weekly once a week, or when the daily run reports items that no longer match.

## What you get
Each run creates a folder in `projects/check-price-index/runs/<date>_<n>/`. What you open is at the top:
- `report.md`: the summary, the index per KVI, active and spend-gated promos, and anything flagged.
- `comparison.csv` and `extracted_prices.csv`: every price and unit price behind the report.

Each step's working files sit in their own folder: `1_search/` and `2_select/` (weekly searches and choices), `1_collect/` and `2_qa/` (daily reads and checks), `3_confirm/` (what you confirmed in a weekly run), and `logs/`.

These folders contain your delivery address, so do not put them on shared drives. They, `history.db` and `dashboard.html` are kept out of git.

**The dashboard:** open `projects/check-price-index/dashboard.html` in your browser. It shows the price index over time as a table: 14 days, 13 weeks or 12 months, or the WBR view with 6 weeks and 12 months side by side, always ending at the period you pick (a calendar of days or weeks, or a year of months; only periods with a run can be picked). The page carries the last 13 months; `history.db` and the run folders keep everything. A bar at the top sets the period, the view and the items (all, regular or economy, with or without min-spend promos) for the whole page. The table shows departments or KVIs; click a KVI for its spec and every item compared on each site, with prices and their trend. It is rebuilt at the end of every run. The written lead is in each run's `report.md`, not on the dashboard. To rebuild it by hand: `python3 scripts/tools/build_dashboard.py`.

## When a run stops
A run stops and asks you when something needs a person. The usual cases:

| Message | What to do |
|---|---|
| Cannot reach Chrome at localhost:9222 | Start Chrome with the command under Setup |
| A site's location is `unverified` (not read, or changed: the old and new text are shown) or `blocked` (does not contain your label) | Check the delivery address on that site in your Chrome. If it is right, tell Claude to continue with that site accepted; later runs then compare with the new reading |
| Login prompt, CAPTCHA or bot check | Log in again or try later. The tool never works around it |
| A site's layout or search changed | Claude repairs it with a repair agent (at most twice a week per site), then reruns |
| A pinned item no longer matches or is out of stock | A backup item is used; run weekly to choose a new one |

## Quality checks
- Compare about 5 prices per daily report (~30 a week) with the live sites. A misread digit is the most likely error.
- Look at low-confidence items first, then medium (the `confidence` column).
- Check that every site shows the same delivery address in the report header.

## What you can change
- **Which KVIs are tracked, and what counts as comparable** (variant, pack size, acceptable fallbacks): `knowledge/config/kvi_list.md`. Each row also sets the search term and where the KVI sits on the dashboard (department, then CDT group). Add rows freely; never rename a KVI id, because the pins and the price history key on it. A new KVI gets its items at the next weekly run.
- **Which companies are compared, and which is yours:** `knowledge/config/competitors.md`, one row per company with its product URL prefix and an own-company flag. Every script reads it. A new company also needs its code in `scripts/sites/<company>.py`, which is built only when you ask.
- **Your personal settings:** `knowledge/config/local_settings.json` (optional, kept out of git; start from `local_settings.example.json`): an expected delivery-location label per site. A file that is not valid JSON stops the run with a message saying how to fix it.
- **Where the dashboard starts:** `SHOW_FROM` in `scripts/tools/build_dashboard.py` (default 2026-10-09: earlier runs used a different KVI list), or `--since` for one build. `EARLY_BEFORE` (2026-10-05) tags runs collected by an earlier version of the tool. Both only matter for history from before those dates; leave them as they are for a new setup.

Check each site's terms of use on automated access.

## For maintainers
- How it is built and why: [DESIGN.md](DESIGN.md). What Claude follows: [SKILL.md](../.claude/skills/check-price-index/SKILL.md) and `workflows/`.
- Run the steps without Claude: `python3 scripts/pipeline/daily_run.py`, and `python3 scripts/pipeline/weekly_run.py`, which stops at each decision (exit code 3) and continues with `--run <folder>`.
- Tests: `python3 -m unittest discover -s scripts/tests -t scripts` (parsing, units, the index, verification, selection checks, the repair budget, the demo; not the live sites).
- Each site's code is `scripts/sites/<site>.py` (product pages and search). Try it with `python3 scripts/tools/test_extractor.py <Company> <url>` and `python3 scripts/tools/test_search.py <Company> --known-answer`.
- Repairs and their cost: `python3 scripts/tools/log_repair.py summary`.
- Dashboard: `scripts/tools/build_dashboard.py` (`--load <run>` adds one run, `--rebuild-history` reloads every run folder into `history.db`). The page template is `scripts/dashboard/template.html`.
