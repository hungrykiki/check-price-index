# Competitive Price Scraper

Metrics marked 'from Jan' are built in the Dec 30–31 eval work.

## Background

The Indonesian retail market is highly price sensitive, especially pertaining to key value items (KVI). KVIs are products that shoppers use as mental price benchmarks to judge whether a store is affordable. Competitive price gaps on these items strongly affect price perception and sales performance, and therefore must be continuously monitored.

## Problem

Monitoring price index of key value items is difficult. First, as sites continuously change layouts, price scrapers often break and require continuous maintenance. Second, prices should only be compared like-for-like (e.g. chicken breast vs chicken wing, normalized for size), which is hard to do through heuristics and requires a level of judgement.

## Hypothesis

If a retailer gets a daily, trusted KVI price index across competitors in under a minute, they will catch competitor moves within a day and respond faster to competitor price changes.

## In scope

- KVI items only (40+), determined manually.
- One delivery address and user account, logged in and set manually. The tool never asks for the address: it records the location each site shows and stops if it changes.
- Weekly matching run to identify anchor items, plus a daily price check of matched products.
- Price index, written report and dashboard.

## Out of scope

- **Automatic repricing.** The tool recommends; a human changes prices.
- Multiple cities and user segments. Current prices depend on the delivery address set.
- Running unattended. It runs on one logged-in Chrome, locally.

## Solution

1. **Weekly matching.** For each KVI, the tool searches each competitor site and shortlists candidates. Claude proposes the best match to ensure like-for-like comparison; the analyst confirms (a pin).
2. **Daily price check.** The scraper reads the pinned product pages, extracts prices (and normalizes them), and computes the index. Prices reported are price paid (including promotion).
3. **Report and dashboard.** The report shows the day's index and the biggest gaps, with a source link for every price. The dashboard shows what changed over time.
4. **Repair.** When a site's layout changes, the repair agent proposes a fix. It's accepted only if the automated acceptance tests pass. Otherwise it rolls back. Every repair is logged with its outcome.

## Success metrics

**Growth**
- **Price Index.** Competitive intelligence enables timely pricing execution against competitors.
- **Price check manhours.** Analyst hours per week on price checks. (measured from Jan; see EVALS.md)
- **Daily price runs per month.** Adoption as proxy for usefulness. (measured from Jan; see EVALS.md)

**Leading**
- **Trusted Coverage.** % of KVI prices each day that are both fresh (< 1 month) and correct (≥ 95%). (measured from Jan; see EVALS.md)

**Model quality**
- **Pass^3.** Match accuracy on the golden set, correct in all k=3 runs. (measured from Jan; see EVALS.md)
- **Override rate.** Share % of Claude's proposed matches the analyst changes. (measured from Jan; see EVALS.md)

**Watch**
- **Wrong price rate.** Error rate over trailing 4 weeks (target < 1%). (measured from Jan; see EVALS.md)
- **KVI price coverage.** KVI silently missing from index (target 0).
- **Report groundedness.** Numbers in the report that exist in the run files. (measured from Jan; see EVALS.md)
- **Daily run time.** Target < 1 minute.
- **Model cost per run.** Target TBD. (measured from Jan; see EVALS.md)

## Rollout

We phase autonomy of the AI tool to manage risk.

| Level | What the AI does | Move up when |
|---|---|---|
| L1 | Proposes matches; the analyst reviews the week's changes before they're saved | Golden set built. L2 runs in shadow mode from Jan: the system marks the picks it would auto-confirm, and their override rate is measured before L2 is switched on. |
| L2 | Auto-confirms unchanged, high-confidence matches | ≥ 95% golden-set accuracy (3 of 3 runs), override rate < 5% for 4 weeks, and wrong-price rate < 1% over those 4 weeks |
| L3 | Runs unattended with alerts | Out of scope for v1 |

## Risk

| Risk | Mitigation | Fallback |
|---|---|---|
| A wrong price, silently | Human confirms matches; variant and pack-size checks; flags on unusually large price moves; source link on every price | Spot-check of about 5 prices per daily report (~30 a week) against the live site |
| Scraper breaks silently | Each run checks that every KVI has a price; failures listed in the report's Flags section | Backups are tried first. If every pin for an item fails, the daily run stops for a manual read, and items that still can't be read are listed as failed in the report. |
| Site blocks or changes | Low frequency, one logged-in session, personal use | Repair agent proposes a fix for review |
| Model cost creeps up | Log tokens and cost per run | Review monthly against the budget |

## AI block

**Example pairs**

| KVI (own store) | Bad match (competitor) | Why it's wrong | Right match |
|---|---|---|---|
| Telur ayam, 10 butir | Telur ayam omega, 10 butir | Different variant | Segari's regular telur ayam, 10 butir |
| Telur ayam, 5 butir | Telur ayam, 6 butir | Different count | Can be matched, but normalized per quantity |

**Golden set:** inputs from past weekly runs and the analyst's confirmed pins as the correct answers. Every new prompt or model is graded on it before use.

**Human review:** at L1, the analyst reviews each week's changes on a confirmation page that highlights what changed, and nothing is saved until they approve. A match is correct only if all four hold:
1. Same product
2. Same variant and grade
3. Same pack size band, compared per unit
4. The price is the one the customer pays (promo marked as promo)

**Online thresholds:**
- Ramp to L2: ≥ 95% golden-set accuracy (3 of 3 runs), override rate < 5% for 4 weeks, and wrong-price rate < 1% over those 4 weeks (~120 spot-checks)
- Roll back to L1: any silent wrong price found in a spot-check, or an override rate above 10% in any week

**Fallback:** Backups are tried first. If every pin for an item fails, the daily run stops for a manual read, and items that still can't be read are listed as failed in the report.

**Cost:** tokens and cost per run are logged from the first runs; the model choice (Haiku vs Sonnet vs Opus) is made against match accuracy and cost.
