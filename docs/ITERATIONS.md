# Iterations: check-price-index

How the tool got to where it is: who built what, how much faster each change made it, where I corrected the AI, and what I learned. The design that came out of it is in [DESIGN.md](DESIGN.md).

## How it was built

I wrote the specification and the rules, reviewed every output, and made the domain calls. Claude Code wrote most of the implementation, and I corrected it where it was wrong. The decisions below are mine.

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

## Where I corrected the AI

The AI proposed or assumed these. My domain knowledge or review changed them.

- **Frozen fish pack size.** The AI read "Nett 132 gr" on a frozen fish pack as its pack size. Nett is the weight after defrosting; the communicated pack size is the frozen weight (250 g).
- **Chili variants.** The AI compared a keriting chili with a besar chili because both were "cabe merah". Do not compare different variants; premium variants may only be backups.
- **Economy items.** The AI used Ekonomis items only as a fallback. Ekonomis items still count against our price index (DESIGN.md, "Economy items count on both sides").
- **"No other economy items."** The AI stated Sayurbox had no other economy items. I asked how it knew. Checking showed a cheaper "150 g (Ekonomis)" option on a product we already pinned. Asking the AI how it knows is what found it.

## Lessons learned

1. **A modeling choice can move the headline more than any price.** Counting competitors' economy items moved the average index from 91.7 to 100.5 on the same day's data (DESIGN.md, "Economy items count on both sides").
2. **Speed was not the only gain.** The bigger change is consistency: a product URL on every pin, location checks, retries and verification against the page, which the first version did not do reliably.
3. **Most of the time was waiting, not work.** A profile showed most of each page's time was fixed waiting, such as 2.5 s for a pop-up that was not there.
4. **A stop is cheaper than a wrong number.** A stop costs me minutes; a plausible wrong number costs a wrong pricing decision.
5. **One path, so breakage shows.** There is no typed fallback for search: a second path would hide a broken URL pattern instead of surfacing it.
6. **A side index hides what matters.** Leaving spend-gated promos in a side index hid them (mangga on 15 Oct: 94.4 on everyday prices, 150.5 with Segari's min-spend promo), so the main index now counts them.
