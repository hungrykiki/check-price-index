# check-price-index

A Claude Code skill that benchmarks an online grocer's prices against its competitors on key value items (KVIs), like for like, every day. It compares Sayurbox with Segari and Astro on 42 KVIs (eggs, chicken, chili, rice and so on) and writes a price index, a report and a dashboard.

**Price index** = our lowest unit price / the lowest competitor unit price x 100. Below 100, we are cheaper.

## The problem

Indonesian grocery shoppers are price sensitive, and they judge a store by a few items they know the price of. A gap on those items shapes price perception, so it has to be watched every day. Two things make that hard:

- **Scrapers break.** Sites change their layouts, and a selector quietly returns the wrong thing.
- **The cheapest search result is the wrong comparison.** "ayam" returns chicken breast on one site and chicken feet on another. The index looks plausible and is wrong. Telling which items are truly comparable takes judgment.

## The approach

Scripts do everything that must be repeatable. The AI sits only where judgment is needed. Each week I review a confirmation page that highlights what changed, and nothing is saved until I approve it.

```
            ┌──────────── YOU ─────────────┐
            │ confirm the weekly matches   │
            │ decide when a run stops      │
            └───────▲──────────────┬───────┘
                    │ asks         │ confirms
┌───────────────────┴──────────────▼──────────────────────┐
│ CLAUDE (SKILL.md): judgment only                        │
│ choose comparable items (weekly) · write the report lead│
└───────┬───────────────────────────────────┬─────────────┘
        │ runs                              │ a site's layout changed
┌───────▼────────────────────────┐  ┌───────▼─────────────────────┐
│ SCRIPTS (no model in the loop) │  │ REPAIR AGENT                │
│ read pinned pages → checks →   │  │ fixes one site's parser:    │
│ unit prices → index → report   │  │ 2 tries, tests, rollback,   │
│ → dashboard                    │  │ at most 2 a week, logged    │
└───────┬────────────────────────┘  └─────────────────────────────┘
        │ drives
┌───────▼────────────────────────┐
│ YOUR CHROME: logged in, one    │
│ delivery address on every site │
└────────────────────────────────┘
```

- **Weekly:** the scripts search every site and list the candidates. Claude chooses the comparable item for each KVI on each site. I confirm, and only then are the matches saved as "pins".
- **Daily:** the scripts re-read the pinned product pages, about 45 seconds for all sites with no model involved. They check each read against the pin and a second price read, compute the index and build the report. Claude adds a short lead.
- **When a check fails, the run stops.** A layout change goes to the repair agent. A block, an unverified address or a large price move comes to me. A stop costs minutes; a plausible wrong number costs a wrong pricing decision.

Why each choice was made, and what I rejected: [docs/DESIGN.md](docs/DESIGN.md).

## Results

**Speed.** The first version had the model drive the browser one page at a time. Moving the page-by-page work into scripts, running the sites in parallel and cutting fixed waits gave this:

| Run | First version | Now |
|---|---|---|
| Daily, all KVIs, 3 sites | about 15 min | about 45 s, end to end |
| Weekly, scripted part | about 54 min | about 1.6 min |

The weekly figure leaves out choosing the items and my review. Every step is in [docs/ITERATIONS.md](docs/ITERATIONS.md).

**A modeling choice moved the headline more than any price did.** Competitors sell economy-grade items ("Ekonomis") that shoppers see as real price points. Counting them moved the average index from **91.7 to 100.5** on the same day's data. Cabe merah went from 88.7 to 116.2. So the index counts economy items on both sides, and every report also shows the index on regular items only. That separates a gap caused by a competitor's economy item from a regular price above the market.

## Quality

How the AI's quality is measured (item selection, the report lead, the repair agent and price-reading accuracy), and what isn't measured yet: [docs/EVALS.md](docs/EVALS.md). Results from January.

## Try it in one minute

The demo needs only Python 3: no Chrome, no logins, no site. It builds the report and the dashboard from three weeks of synthetic runs. Every price is made up.

```
git clone https://github.com/hungrykiki/check-price-index && cd check-price-index
python3 .claude/skills/check-price-index/scripts/tools/demo.py
open demo/output/dashboard.html        # Windows: start, Linux: xdg-open
```

![Dashboard](docs/dashboard.png)

KVI names are in Indonesian, as the sites show them: telur = eggs, beras = rice, bawang putih = garlic, bawang merah = shallots, cabe merah = red chili, dada ayam = chicken breast, tempe = tempeh, tomat = tomatoes, pisang = bananas; Ekonomis = economy grade, butir = pieces.

The report for the latest demo run is in `demo/output/runs/2026-12-13_1/report.md`.

## Run it for real

1. Start Chrome in its own profile with remote debugging, and keep it open while a check runs:
   - macOS: `open -na "Google Chrome" --args --remote-debugging-port=9222 --user-data-dir=$HOME/chrome-bench`
   - Windows: `"C:\Program Files\Google\Chrome\Application\chrome.exe" --remote-debugging-port=9222 --user-data-dir=%USERPROFILE%\chrome-bench`
   - Linux: `google-chrome --remote-debugging-port=9222 --user-data-dir=$HOME/chrome-bench`
2. In that Chrome, log in to each site and set the same delivery address on all of them.
3. Install the dependencies:
   - Python: `pip install -r requirements.txt`
   - jq (macOS: `brew install jq`). The hook that asks you before the pins are written uses it. Without jq, it asks before every shell command.
4. Start [Claude Code](https://claude.com/claude-code) from the repository root and type `/check-price-index weekly` the first time, then `/check-price-index daily`.

Each run writes a folder under `projects/check-price-index/runs/` and rebuilds `projects/check-price-index/dashboard.html`. The full runbook, including what to do when a run stops, is in [docs/OPERATING.md](docs/OPERATING.md).

## How it was built

I wrote the spec and the rules and made the domain calls: what counts as comparable, how economy items and minimum-spend promos enter the index, and where a person must approve. Claude Code wrote most of the code; I reviewed every output and corrected it where it was wrong. For example, it read a frozen fish pack's defrosted "Nett" weight as its pack size, and it compared two chili varieties because both were called "cabe merah". [It started as an agent driving the browser and became a pipeline of scripts with the model at a few decision points, because that was faster and more consistent](docs/DESIGN.md#1-where-the-ai-sits).

## Responsible use

- **Personal, low-frequency use.** One logged-in session: a daily read of the pinned product pages and a weekly search. Check each site's terms of use on automated access before you run it.
- **No logins, no address changes, no workarounds.** The tool never logs in and never sets or changes an address. If a site shows a login prompt, a CAPTCHA, a block or a different location, it stops for that site and tells you.
- **Gated autonomy.** Matching runs at rollout level L1: each week's changes are approved before they're saved, and Claude Code asks again before the pins are written. Auto-confirming unchanged, high-confidence matches (L2) is gated on measured accuracy, in shadow mode from January; see the [PRD](docs/PRD.md). A new site's parser is never built automatically. The repair agent can change how a page is read, but a fix is kept only if the automated tests pass, within a budget; otherwise it's rolled back.
- **It recommends; people set prices.** There is no automatic repricing.
- **Your data stays local.** Run folders, `history.db` and the dashboard hold prices for your delivery address. They are kept out of git, and so is any `.env` file.
- **Not affiliated** with Sayurbox, Segari or Astro, or endorsed by them. A personal project; all product links point to public pages.

## Docs

- [docs/PRD.md](docs/PRD.md): for product managers. The problem, hypothesis, scope, success metrics and rollout.
- [docs/DESIGN.md](docs/DESIGN.md): for engineers and reviewers. The architecture, the system design decisions and how the index is defined.
- [docs/EVALS.md](docs/EVALS.md): for anyone judging the AI. Where it acts, what counts as correct, and how each is measured.
- [docs/ITERATIONS.md](docs/ITERATIONS.md): for anyone curious how it was built. The speed history, where I corrected the AI, and lessons learned.
- [docs/OPERATING.md](docs/OPERATING.md): for the person running it. Setup, daily and weekly runs, stops and quality checks.
