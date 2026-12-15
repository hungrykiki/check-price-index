# Report layout

`scripts/pipeline/build_report.py` writes `report.md` from a run's files in this layout. Claude reads it, adds any judgment the data cannot show (why a gap exists, what to do), and reports what to act on first. Edit the script, not this file, to change the layout; keep this file in step.

```
# Competitor Price Benchmark: <run id>
Run date, delivery location per site (and any recorded for the first time), competitors covered, index definition (gated promos count)

## Summary
Average index (gated promos counted), regular items only (same), and without gated promos; counts: cheapest
(index < 100), parity (100 to 105), more than 5% above; "Act on first": the biggest gaps and what they are against
(economy item, min-spend promo). Every figure counts gated promos unless it says "without gated promos"

## Item comparison
One row per keyword: unit, the unit price per site (economy items marked, gated
price in brackets), the lowest competitor item at the price a shopper pays, price index, the index without gated
promos, and the index on regular items only (economy items left out on both sides). High on both: our regular price is above the market. High overall but low on
regular items: the gap is a competitor's economy item

## Gated promos
Promos that need a minimum spend: site, KVI, everyday price, gated price, discount, the index with gated promos,
condition.
Per-order caps are listed below the table, marked as caps ("none found" if there are none)

## Flags
Promos active; low and medium confidence matches; backups used; out of stock; KVIs with no index;
blocked, failed or unverified sites (location included)

## Appendix
Every item compared: site, item and chip, pack, price, unit price, confidence, product URL
```

## The lead
Claude adds the lead directly under the title after the script has built the report. Written for the person who sets Sayurbox's prices; it stays in `report.md` (the dashboard's summary covers the same ground from the numbers, for leadership).
- **At most 3 bullets, one or two lines each** (lines starting "- "), in this order:
  1. **Act on:** the largest gaps (index above 105), at most 3, each with the competitor and item it is against, and whether that item is an economy item or a promo.
  2. **Where we stand:** the average index on all items and on regular items only (both count gated promos, as the report's summary does), and where Sayurbox is cheapest. Add the index without gated promos when it differs by 1 point or more.
  3. **Not price issues** (only if any): KVIs whose index rests on our usual item being sold out, KVIs with no index, a site whose location was not verified.
- **A KVI whose index is high because our usual item was sold out goes in bullet 3, not bullet 1.** Its number is about availability, not price.
- **Plain words only.** No run IDs, file names, pins, chips, confidence levels or the delivery address. Say "our usual item was sold out", not "backup used".
- **Only numbers from the run files** (`comparison.csv`, `report.md`). A percent gap is the index minus 100; compute nothing else.
- **Promos:** the index counts min-spend (gated) promos, on both sides. Say when a competitor's low price is a promo, and whether it needs a minimum basket or is time-limited.
- **Explanations** start with "Possible reason:" and only state a fact the report shows (for example: the cheapest competitor item is an economy item and Sayurbox has none).
- **No predicted outcomes.** Do not say what an action would achieve ("would close most of the gap"); the data cannot show it. An action may be named as an option for the reader to weigh.
- **Mention any site whose delivery location was not verified by the script,** because its prices may be for a different area. Name the site only, never the address.
