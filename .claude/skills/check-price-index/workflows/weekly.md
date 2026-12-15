# Weekly mode: search every site, choose the comparable items, refresh the pins

One resumable command runs the weekly flow. It owns the order of the steps and stops (exit code 3) at each decision; you make the decision and run it again. A weekly run can be limited to named keywords (the KVI ids in the first column of `knowledge/config/kvi_list.md`); only their pins are replaced. Each site is searched with the list's "Search term", and results stay filed under the KVI id.

```
python3 scripts/pipeline/weekly_run.py [--keywords telur "cabe merah"]          # first call: creates the run folder
python3 scripts/pipeline/weekly_run.py --run $RUN [...]                         # every later call
```

## 1. Capture (script)
The first call searches every keyword on every site (each site's own search URL, default sort, never sorted by price), keeps 12 organic tiles per search, and reads the Sayurbox pack options. It stops before the selection if:
- **a site is blocked, or its location is unverified or changed:** ask the user, showing the old and the new text. If they confirm the address, run again with `--accept-location <Company>`.
- **a search failed with type `layout`:** the site's search page changed. Repair it in `REPAIR-SEARCH` mode (`workflows/daily.md`, "Repairing a site"), then run again with `--recapture --sites <Company> --keywords <failed keywords>`.
- **a search failed to load** (network or browser): run again with `--recapture` for those keywords.

## 2. Choose the items (judgment)
At "selection needed", read `$RUN/2_select/candidates.md`: per keyword, the spec and its size band; per site, the current pins and whether they still appear, every tile with mechanical flags (in band, economy, pinned, out of stock), and the Sayurbox pack options. The flags check sizes only; the variant and cut are your judgment.

Choose under `knowledge/rules/selection_rules.md` and write `$RUN/2_select/selections.csv` in its format. If a site's plain search shows nothing that fits, run an extra search first: `--extra "Segari=dada ayam boneless@ayam"`. Then run the command again.

## 3. Read and confirm
The next call validates `selections.csv` (it stops on errors such as a bad URL or two primaries), reads the product pages, and writes `$RUN/3_confirm/confirm.md`: the confirmation table, gaps, pages it could not read, size-band warnings, and what changes against the current pins. At "confirmation needed":
- **Show `confirm.md` to the user** and wait for their answer. If the user said to run end to end without checks, proceed and flag low-confidence picks in the report.
- To change a pick, edit `selections.csv` and run again without `--confirmed`; only the changed picks are read (readings from earlier in the run are reused for an hour, `--fresh` reads every page) and `confirm.md` is rebuilt. A Sayurbox pack size that would not select is marked "(not available)" in `candidates.md`: pick another.

## 4. Write the pins (only after the user confirms)
```
python3 scripts/pipeline/weekly_run.py --run $RUN --confirmed
```
Writes the pins for the refreshed (company, keyword) pairs, computes the index and builds the report. Claude Code asks the user before this command runs (a hook in `.claude/settings.json`), so the pins are never written without them. Then add the lead and refresh the dashboard (SKILL.md, "End every run", steps 3 and 4).

## Running a step by hand
The driver calls these, and they still work on their own: `weekly_capture.py capture | read | chips | write-pins` and `weekly_select.py candidates | validate | confirm`.

## Product URLs
Every pin needs a product URL: the tile's own link, absolute, with the query string and fragment removed.
- Sayurbox: `https://www.sayurbox.com/product/<slug>-<id>`
- Segari: `https://segari.id/p/<slug>`
- Astro: `https://www.astronauts.id/p/<slug>-<id>`
