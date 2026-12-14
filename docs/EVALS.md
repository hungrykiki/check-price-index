# Evals: check-price-index

Where the AI acts, what counts as correct, and how each is measured. The targets come from [PRD.md](PRD.md); the checks already in the pipeline are in [DESIGN.md](DESIGN.md), decision 5. No eval has been run yet: every result below is TBD.

The AI acts in three places: choosing the items to compare (weekly), writing the report lead, and repairing a site's extractor. Price reading is done by scripts, not the AI, but it is measured here too because every index rests on it. The PRD's growth and leading metrics are in the results table as well.

## 1. Item selection (weekly)

**What the AI does.** For each KVI and site, Claude chooses the comparable item from the search candidates, under `knowledge/rules/selection_rules.md` and the spec in `knowledge/config/kvi_list.md`. I review the week's changes before they are saved as the pins.

**What counts as correct.** A match is correct only if all four hold:
1. Same product
2. Same variant and grade
3. Same pack size band, compared per unit
4. The price is the one the customer pays (promo marked as promo)

**How it is measured.**
- **Pass^3:** match accuracy on the golden set, correct in all k=3 runs. The golden set is the inputs from past weekly runs, with my confirmed pins as the correct answers. Every new prompt or model is graded on it before use.
- **Override rate:** the share of Claude's proposed matches I change.

**Checks today.** The driver validates the picks (format, URL, roles, size band, stock) before I see them, and Claude Code asks me before any command that writes the pins.

## 2. Report lead

**What the AI does.** Claude writes at most 3 bullets under the report's title: what to act on, where we stand, and what is not a price issue (`knowledge/rules/report_template.md`, "The lead").

**What counts as correct.** Only numbers from the run files (`comparison.csv`, `report.md`); a percent gap is the index minus 100, and nothing else is computed. No predicted outcomes. Explanations start with "Possible reason:" and only state a fact the report shows.

**How it is measured.**
- **Report groundedness:** the numbers in the report that exist in the run files.

**Checks today.** The rule is an instruction, not yet checked by code.

## 3. Repair agent

**What the AI does.** The `site-extractor` agent fixes one site's extractor when the checks classify a failure as a layout change (product pages) or a changed search (weekly).

**What counts as correct.** The repair passes its acceptance test, which the orchestrator runs again after the agent finishes: the collector and QA for product pages, or the known-answer test for search (searching each pinned item must bring back its pinned URL).

**How it is measured.** Every repair is logged in `repair_log.csv` with its time, tokens and outcome (accepted, rolled back, not a layout change, stopped). `python3 scripts/tools/log_repair.py summary` prints repairs, acceptance rate, minutes and tokens per site.

**Checks today.** The agent first checks that the failure still happens. It backs up the file and gets at most 2 attempts, and a failed repair is rolled back. A site gets at most 2 repairs a week.

## 4. Price-reading accuracy

**What reads the prices.** One parser per site reads the pinned product pages. No model is involved.

**What counts as correct.** The price, list price, pack size and promo terms match the live page for the delivery address.

**How it is measured.**
- **Wrong price rate:** the error rate over the trailing 4 weeks, from spot-checks against the live site: about 5 per daily report (~30 a week).
- **KVI price coverage:** KVIs silently missing from the index.

**Checks today.** Every page read checks name, chip and pack size against the pin, and a second price read must agree. Each price is compared with its own last three readings, and a move over 40% is re-read. Every pin must have a row.

## Results

| Metric | Target (PRD) | Result |
|---|---|---|
| Item selection: Pass^3 on the golden set | ≥ 95% (3 of 3 runs) | TBD: measured from Jan |
| Item selection: override rate | < 5% for 4 weeks | TBD: measured from Jan |
| Report lead: groundedness | Not set | TBD: measured from Jan |
| Repair agent: acceptance rate | Not set | TBD: measured from Jan |
| Repair agent: tokens per repair | Not set | TBD: measured from Jan |
| Price reading: wrong price rate | < 1%, trailing 4 weeks | TBD: measured from Jan |
| Price reading: KVIs silently missing | 0 | TBD: measured from Jan |
| Model cost per run | TBD | TBD: measured from Jan |
| Trusted coverage: KVI prices each day both fresh (< 1 month) and correct | Correct ≥ 95% | TBD: measured from Jan |
| Price check manhours per week | Not set | TBD: measured from Jan |
| Daily price runs per month | Not set | TBD: measured from Jan |

Rolling back to rollout level L1, where each week's changes are reviewed before they're saved (PRD): any silent wrong price found in a spot-check, or an override rate above 10% in any week.
