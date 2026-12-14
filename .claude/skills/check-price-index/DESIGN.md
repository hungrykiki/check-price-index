# Design decisions: check-price-index

A tool that benchmarks an online grocer's prices against its competitors on key value items (KVIs). This file explains why it is built the way it is: the problem, the principles, how the parts fit together, the system design and metric decisions I made, the places I corrected the AI, what I chose not to build, and the limits. For how to run it, see [README.md](README.md).

## The problem

I need to know how my prices compare with competitors on the items shoppers use to judge a grocer. Two things made earlier price scrapers unreliable:

1. **They break.** Scrapers written with Playwright were finicky: sites change their layouts and a selector quietly returns the wrong thing.
2. **Comparing "the cheapest result" is wrong.** Taking the cheapest top result for a keyword is easy, but without mapping like to like it compares different things. "ayam" returns chicken breast on one site and chicken feet on another, and the index looks plausible and is wrong.

AI helps in exactly two places: it can **repair** extraction code when a site changes, and it can apply **judgment** to decide which items are truly comparable. Everything else should stay deterministic.

## How it was built

I wrote the specification and the rules, reviewed every output, and made the domain calls. Claude Code wrote most of the implementation, and I corrected it where it was wrong. The decisions below are mine.

## Principles

1. **Scripts where the answer must be repeatable, AI where it needs judgment.** Searching, reading pages, unit math, quality checks and the report numbers are scripts. Choosing comparable items and reading what the gaps mean is where AI helps.
2. **A human confirms any step that changes saved data.**
3. **Never guess a number.** An unreadable price or pack size stays blank with a note.
4. **Measure what a shopper perceives, not what is easiest to scrape.**

## How the parts fit together

The system has a brain (Claude, steered by the docs), hands (deterministic scripts that drive my Chrome), and memory (config, knowledge and one folder per run), with checkpoints in between: automatic quality gates, and me.

```
                    ┌──────────────── ME ─────────────────┐
                    │ set the address · confirm the pins  │
                    │ decide on stops · read the report   │
                    └────────▲───────────────────┬────────┘
                             │ asks / reports    │ instructions
┌────────────────────────────┴───────────────────▼────────────────────────┐
│ ORCHESTRATOR: Claude following SKILL.md and workflows/daily|weekly.md   │
│ judgment only: choose items · route QA results · write the report lead  │
└──────┬────────────────────┬───────────────────────┬─────────────────────┘
       │ runs               │ reads when needed     │ hands over "layout" failures
┌──────▼──────────────┐ ┌───▼────────────────┐ ┌────▼────────────────────┐
│ PIPELINE (scripts)  │ │ KNOWLEDGE          │ │ REPAIR AGENT            │
│ daily: collect → QA │ │ config/ I own it   │ │ site-extractor: fixes   │
│  → compute → report │ │ rules/  policy     │ │ pages or search; backup,│
│ weekly: capture →   │ │ sites/  learned    │ │ 2 tries, tests, log,    │
│  [select] → read →  │ └────────────────────┘ │ cost budget             │
│  [confirm] → pins   │                        └────┬────────────────────┘
└──────┬──────────────┘                             │ edits
       │ uses                  ┌────────────────────▼───┐
       ├──────────────────────►│ SITE ADAPTERS          │
┌──────▼──────────────┐        │ one per site, one      │
│ SHARED LIB          │        │ contract (_template.py)│
│ parsing · units ·   │        └────────────┬───────────┘
│ columns · run log   │                     │ drive
└─────────────────────┘        ┌────────────▼───────────┐
                               │ MY CHROME (port 9222)  │
                               │ logged in, one address │
                               └────────────────────────┘
STATE: tracked_skus.csv (the pins, in git) · runs/<date>_<n>/ (one folder per run)
```

| Component | What it does | Design idea |
|---|---|---|
| Orchestrator (`SKILL.md`, `workflows/`) | Claude makes the judgment calls: which items are comparable, what to do when a check fails, what the gaps mean | The model sits at decision points, never inside the page-by-page loop |
| Pipeline (`scripts/pipeline/`) | Collects, checks, computes and reports. `daily_run.py` and `weekly_run.py` own the order of the steps and stop when a decision is needed; the weekly one also prepares the selection (candidates, validation, the confirmation table) | A pipeline with gates; every number comes from code |
| Site adapters (`scripts/sites/`) | One file per competitor returns name, price, list price, pack size, stock, chip and promo terms | One contract, one implementation per site: a site change touches one file |
| Shared library (`scripts/lib/`) | Price and size parsing, units, columns, the browser connection, stage timing | Every script agrees on what "500 g" or "Rp12.500" means |
| Browser | The scripts attach to my logged-in Chrome over the debugging port | Safety by capability: there is no login or address code to misuse |
| Knowledge (`knowledge/`) | `config/` is mine (KVIs, spec hints, pins), `rules/` is policy, `sites/` is what was learned about each site | Split by owner and rate of change; each step reads only what it needs |
| Repair agent (`site-extractor`) | Fixes one site's adapter when its product pages or its weekly search changed | A bounded autonomous loop: backup, at most 2 attempts, acceptance tests (the orchestrator re-runs them), rollback; at most 2 repairs per site a week, each logged with its cost |
| Quality gates | Checks every read (name, chip, pack size against the page, a second price read) and every SKU against its own history, then routes each failure type | Fail visibly; never a plausible wrong number |
| Me | Set the address and logins, confirm the weekly selection, decide on blocked, unverified or drifting sites | A person approves every change to saved data; Claude Code asks me before any command that writes the pins |
| State | The pins decide what is compared; each run folder holds every intermediate file; `history.db` copies every run for the dashboard | Files are the hand-off between steps, so a run can be audited and any stage re-run |

**Daily** (cheap, no model in the loop): `daily_run.py` collects the pinned items from all sites in parallel, runs the checks, computes the index and builds the report; Claude adds the lead. If a check fails, it stops: a layout change goes to the repair agent, a block or a large price move comes to me.

**Weekly** (where the judgment happens): `weekly_run.py` searches every site and lists the candidates, then stops; Claude chooses the comparable items under `knowledge/rules/selection_rules.md`. The driver checks the picks, reads those pages and builds the confirmation table, then stops again; I confirm, and only then does it write the pins and build the report. A changed search page goes to the repair agent, as on the daily side.

## System design decisions

The architectural choices: for each, the options I had, what I chose, why, the trade-off I accepted, and when I would choose differently. 

### 1. Where the AI sits
- **Options:** (a) scripts only, no AI; (b) an agent that drives the browser and decides every step; (c) scripts for everything that must be repeatable, the model only where judgment is needed.
- **Chosen:** (c).
- **Why:** (a) is what broke before: scripts alone break when sites change, and cannot judge which items are comparable. (b) was my first version: about 54 minutes per weekly run and 15 minutes per daily run, with pins, location checks and verification done unreliably (see "How much faster it got"). 
- **Trade-off:** more code to own; every site needs a parser and every step a script.
- **Revisit when:** reading every page with a model becomes as cheap, fast and consistent as a parser.

### 2. How items are matched across sites
- **Options:** (a) the top search result; (b) matching rules (keywords and size limits); (c) model judgment against the spec I keep for each keyword in `knowledge/config/kvi_list.md`.
- **Chosen:** (c). The model proposes the matches in the weekly run, I confirm them, and daily runs re-read the confirmed items (the "pins"). That is why there are two cadences: weekly decides what to compare, daily only re-reads.
- **Why:** (a) compares different products (see "The problem"). (b) is brittle: every site names the same product differently ("Sayurbox Boneless Dada Ayam", "Dada Ayam Boneless Frozen"), and a rule cannot tell which differences matter. The model can, when it is given the spec and the selection rules.
- **Next:** a Customer Decision Tree (CDT), which states which items shoppers treat as substitutes (for example fresh against frozen, or 150 g against 250 g). It would give the model's judgment an explicit basis instead of my hand-made spec hints. But this would be mostly relevant if we're trying to build a Price Index for the full assortment. For KVI specifically, it's enough to maintain as it is as the list is short.

### 3. How each page is read
- **Options:** (a) the model reads every page; (b) fixed per-site parsers; (c) fixed parsers, plus a bounded repair agent that fixes a parser when the checks say its site changed.
- **Chosen:** (c). One parser per site behind one contract, so a site change touches one file; site knowledge lives in `knowledge/sites/`, apart from the code.
- **Why:** model reads were the slow part of the first version, and a misread digit is the most likely error. A parser gives the same answer every time and is checked against a second, independent read of the price. The repair agent only acts on a classified layout failure: it backs up the file, gets at most two attempts, must pass the collector and QA, and rolls back otherwise.
- **Trade-off:** repairs are expensive. Each one runs the most capable model (Opus), opens live pages, and re-runs the collector and QA on every attempt, so the cost of repairs must be monitored carefully, per repair and across runs. Every repair is logged with its time, tokens and outcome (`repair_log.csv`), a site gets at most two repairs a week, and the agent first checks that the failure still happens before spending anything. The same agent repairs the weekly search, which lives in the same site file, and must pass a known-answer test: searching each pinned item must bring back its pinned URL.
- **Revisit when:** layout breakages become frequent enough that repairs cost more than model reads. 

### 4. Who controls the run
- **Options:** (a) the agent decides each next step; (b) a deterministic driver owns the sequence and calls the model at decision points.
- **Chosen:** (b) for both. `daily_run.py` and `weekly_run.py` run every stage and stop with exit code 3 when a decision is needed; the model decides, then the driver is run again.
- **Why:** both run often (daily every day, weekly every week), so their mechanical steps belong in code: done once, the same way every time. In the weekly run that is listing the candidates, checking which pins still appear, gathering pack options, validating the picks and building the confirmation table. The judgment stays open: inside the selection step the model can run extra searches and re-pick; the driver controls the transitions, not the judgment. My confirmation is enforced, not just instructed: Claude Code asks me before any command that writes the pins.
- **Trade-off:** more code to maintain, and the driver must be resumable, because weekly selection loops back (a page cannot be read, so re-pick).

### 5. How results are trusted
- **What is checked**, in the order a run reaches it (check, then what happens when it fails):
  - **Start of every run:** the delivery location must match the expected label. Otherwise the run stops and asks me.
  - **Weekly search:** every search must return tiles with names and prices. Otherwise the repair agent fixes the search.
  - **Weekly selection:** the picks are validated (format, URL, roles, size band, stock). Errors stop the run; warnings go into the confirmation.
  - **Weekly confirmation:** I review the proposed pins, and Claude Code asks me before any command that writes them.
  - **Every page read:** name, chip and pack size must match the pin, and a second price read must agree. Otherwise a backup is tried, or the confidence drops.
  - **After collection:** each price is compared with its own last three (a move over 40% is re-read), and every pin must have a row. A broken extractor goes to the repair agent; drift or a block comes to me.
  - **Compute:** every row must convert to a comparable unit. Otherwise the run stops until I fix it.
  - **Repairs:** the agent first checks the failure still happens. Its acceptance test (the collector and QA, or for a search the known-answer test: searching each pinned item must bring back its pinned URL) is run again after it finishes. At most 2 repairs per site a week, each logged with its cost. A failed repair is rolled back.
  - **Report:** the lead may only use numbers from the run files. This is an instruction, not yet checked by code.
  - **After the run:** I spot-check about five prices against the live sites (README, Quality checks).
- **Why:** a stop costs me minutes; a plausible wrong number costs a wrong pricing decision. 
- **Trade-off:** more stops that need me, for example when a pinned item is out of stock.

### 6. Where state and knowledge live
- **Options:** (a) a database; (b) a vector store searched by similarity (RAG); (c) files: one folder per run, the pins as a CSV in git, and knowledge as markdown organized by site and step.
- **Chosen:** (c).
- **Why:** every run can be audited, and any stage re-run, from its own folder. The knowledge is small (under a thousand lines) and every step knows exactly which file it needs, so looking it up by site and step is exact; similarity search would add an index to maintain and could miss. Git gives the pins a history and an undo.
- **Trade-off:** questions across runs need a script (the drift baseline is one).
- **Revisited 2026-10-09:** to see the index over time, every run is also copied into one SQLite table (`history.db`), from which `dashboard.html` is built after each run. The run folders stay the source of truth: the database is derived and can be rebuilt from them at any time, and every past run is recomputed with today's rules so the history compares like with like.

### 7. Where it runs
- **Options:** (a) a hosted, scheduled service; (b) a Claude Code skill I run on my own machine.
- **Chosen:** (b).
- **Why:** the scripts drive my own logged-in Chrome, which holds the delivery address, and weekly runs need my confirmation (decision 2).
- **Trade-off:** nothing runs unattended, and it depends on my machine being on.
- **Revisit when:** daily runs should happen without me; that would also need stricter permissions (no file edits, no browser fallback) and a sandbox.

### 8. What I chose not to build

- **No automatic login or address changes.** Prices depend on the delivery address, so every site must use the same one. Entering credentials adds risk, and I know which address is right. The tool checks the location and stops a site on a mismatch.
- **No autonomous pin writes.** The pins decide what every later run compares. Fully automating the choice would need data on how shoppers see the assortment (a Customer Decision Tree: which items they treat as substitutes). Without it, the hints in `knowledge/config/kvi_list.md` are my hand-made stand-in, and a person confirms the selection. All KVIs are price sensitive by definition, so the question is which item best represents each one.
- **No extractor is built automatically.** A new site gets one only when I ask and after it has been checked by hand, so an unreviewed parser never enters the daily path.

## Metric decisions

What the index measures. These are domain choices, not architecture.

### Like-for-like unit prices against the cheapest competitor
- **Decision:** a comparable spec per keyword (variant, cut, pack-size band), the best-matching item on every site, a unit price (per 100 g, per piece), and our price / lowest competitor price x 100. The lowest competitor, because shoppers are very price-sensitive on these items and compare across platforms.
- **Rejected:** the first or cheapest search result: faster, and wrong in the way described in "The problem".

### Economy items count on both sides
- **Decision:** a competitor's "Ekonomis" item, despite reduced quality, is a real price point a shopper sees, so it counts against us; our own economy option counts for us. Every report also shows the index on regular items only, so a gap that comes from a competitor's economy item (high overall, low on regular items) is told apart from a regular price that is above the market (high on both).
- **Rejected:** economy items as backups, used only when the regular item is out of stock.
- **Evidence:** on the same day's data, counting competitors' economy items moved the average index from 91.7 to 100.5 (cabe merah from 88.7 to 116.2); counting our own cheaper "150 g (Ekonomis)" option brought cabe merah back to 109.0. A modeling choice moved the headline number more than any price did.

### Spend-gated promos count in the main index
- **Decision:** a price that needs a minimum basket (Segari telur at Rp 5,000 against Rp 23,900, minimum spend Rp 119K) is kept as `gated_price`, apart from the everyday price. Since 2026-10-16 the index the report, the lead and the dashboard lead with counts it, on both sides; the everyday index is shown next to it as "without gated promos", and the dashboard can switch to it. Per-order caps ("Maks 5") are noted separately, because they do not change the price.
- **Why:** these promos win baskets, so they affect performance; leaving them in a side index hid them (mangga on 15 Oct: 94.4 on everyday prices, 150.5 with Segari's min-spend promo).
- **Trade-off accepted:** the main index can swing on one promo (telur once went from 81 to 386). The report prints the "without gated promos" figure next to it, and the dashboard shows it when Gated prices is unticked, so a promo-driven swing can be told apart.
- **Rejected:** ignoring the promo (hides real price perception); `compute_index.py` still writes both indexes (`price_index` everyday, `price_index_with_gates`), so the choice is made where they are reported.

### Search results as a shopper sees them
- **Decision:** the site's own search, in its default order; never sorted by price. The default order is what the site chooses to show shoppers, which is part of price perception.
- **How:** the scripts open the site's search URL directly. On 2026-10-05 this gave the same results as typing into the search bar (Segari identical on all 8 keywords, Astro on 7; Sayurbox differed only in minor ordering), without the clicks and pop-ups that broke. There is no typed fallback: a second path would hide a broken URL pattern instead of surfacing it.

## How much faster it got

Each iteration took model work or waiting out of the loop. Times are from the run logs; the first version is the baseline.

1. **Start: the model drove the browser,** one page at a time from screenshots.
   A daily run of 1 keyword on 2 sites took about 403 s; 7 keywords on 3 sites about 15 minutes; a weekly run about 54 minutes.
2. **Read page text instead of screenshots, and pin product URLs** so daily runs skip the search.
   The 1-keyword daily run: 403 s to 167 s.
3. **Move the page-by-page work into scripts,** so no model call sits between pages.
   1-keyword daily: 167 s to 17 s. Full daily: about 15 minutes to 173 s. Weekly scripts: 54 minutes to about 10.6 minutes.
4. **Run the three sites in parallel** (2026-10-05).
   Daily collection: 163 s to 77 s. Weekly searches: about 7.5 minutes to 2 minutes; weekly page reads: 3.1 minutes to 37 s.
5. **Wait for the page itself instead of fixed pauses.** A profile showed most of each page's time was fixed waiting, such as 2.5 s for a pop-up that was not there.
   Astro: 76 s to 31 s. Daily collection: 77 s to about 40 s.
6. **Open each site's search URL directly** instead of typing into the search bar; it gives the same results.
   Weekly searches: 2 minutes to under 1 minute.
7. **One command per run** (`daily_run.py`, `weekly_run.py`) instead of the model starting each stage.
   Removed about 28 s of waiting between the daily stages, and moved the weekly preparation (candidates, checks, the confirmation table) into code.

**Where it stands**

| Run | First version | Now |
|---|---|---|
| Daily, all KVIs, 3 sites | about 15 min | about 45 s, end to end |
| Weekly, scripted part | about 54 min | about 1.6 min (plus 1 to 2 min for Sayurbox pack options) |

How to read this:
- **Weekly is not like for like.** Choosing the items, my confirmation and the report lead come on top of the scripted time. The weekly driver now times them, so the next full run will show the real total.
- **Sites vary.** The same run can take noticeably longer on a slow day; treat the figures as typical.
- **Speed was not the only gain.** The bigger change is consistency: a product URL on every pin, location checks, retries and verification against the page, which the first version did not do reliably.
