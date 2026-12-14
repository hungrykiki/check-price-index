# Reading sites by hand (fallback)

Use this only when a script cannot do the job: Chrome is not running in debug mode, a site has no extractor (`build`), a repair failed, a pair is in `fallback_pairs`, or a weekly search flow broke. Tell the user which site is read by hand and why.

## Rules for every page
- Use the browser tools (Claude in Chrome; load them with tool search if they are deferred). Read page text or run a short JavaScript snippet, never screenshots, unless prices or names are drawn as images; then say so in `notes`.
- A login wall, CAPTCHA or bot check: stop on that site, log it as `blocked` and tell the user. Never create accounts or enter passwords.
- Decline non-essential cookie banners. A slow or failed page: retry once, then log it as `failed`.
- Write rows to `$RUN/extracted_prices.csv` following `knowledge/rules/extraction_schema.md`. Leave unreadable cells blank with `confidence = low` and a note, and cross-check unusual prices (a misread digit, such as 12.500 read as 12.800, is the most common error).
- Log each site's `collect` stage with `python3 scripts/tools/log_stage.py $RUN collect <site> - start|end`.

## Daily: pinned items
Collect every keyword in one pass per site, with sites in parallel tabs. For each site:
1. Open each pinned `product_url` and read its name, price, pack size and stock in one JavaScript call per page. No commentary or re-checks between pages.
2. Check that the name and pack size match the pinned row and that it is in stock. Write one row with `selected = Y` and `notes = daily pinned`.
3. For a row that fails step 2 (delisted, mismatched, out of stock): open each `backup` by its `product_url` and record the first that matches and is in stock. Only if the primary and every backup fail, search the keyword for the primary's `sku_name` (at most 12 tiles). If that also fails, leave the row blank and add the company and keyword to the "needs refresh" list in Flags. Never substitute an unpinned product silently.
4. When a backup or a search result is used instead of the primary, set `notes = backup used` (or `primary re-found by search`) and list it in Flags.
5. If a price differs by more than 40% from the SKU's baseline (the median of its last 3 earlier runs, as reported in `fallback_pairs`), re-read the page once before recording it, and list it in Flags either way.
6. Read the delivery location once per site, in the first page read, and compare it with the site's notes (`knowledge/sites/<site>.md`). Stop and tell the user if it differs or a login prompt appears.

For a spend-gated promo, open the promo's terms link and fill `gate_condition`, `gate_min_spend` and `gated_price` yourself.

## Weekly: search results
For each competitor and keyword: open the site's search URL (in the site's notes, "Current behavior") or type the keyword into its search bar, keep the default sort, and read the results as text.
1. Read up to 12 organic tiles with each tile's link in one JavaScript pass: rank, text, sponsored flag, link. Sponsored tiles are recorded and flagged but do not count toward the 12. If fewer than 12 results exist, capture all.
2. A tile with no readable link: click it and read `location.href` on the product page. A URL found any way other than the tile's own link is checked once: load it and confirm the name and pack size match the tile.
3. Append rows after each keyword, so an interrupted run survives.
4. If a working way of reading a site is new, save it in that site's notes and check 5 tiles against the screen first.
