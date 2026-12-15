# Astro

Current behavior comes first. The dated findings under History are kept word for word for repairs; where they disagree with Current behavior, Current behavior wins.

## Current behavior
Checked 2026-10-05.

**Search (weekly capture)**
- Code: `search()` and `SEARCH_URL` in `scripts/sites/astro.py` (moved there from `weekly_capture.py` on 2026-10-09). Test it with `python3 scripts/tools/test_search.py <Company> --query "<keyword>"` or `--known-answer`.
- URL: `https://www.astronauts.id/search?q=<term>&source=homepage`. Tiles are the `a[href*="/p/"]` links (two per card, de-duplicated); the reader keeps the first 12. A "Produk Terkait" carousel of unrelated items follows the organic tiles.
- Tile link: `/p/<slug>-<id>`; remove the `?locationId=...&cartType=...` query string. The slug ends in the pack size (`...-250gram-25019`), which is the reliable size when a tile shows none.
- No sponsored marker seen.

**Product page (`scripts/sites/astro.py`)**
- The product block starts at `<h1>`. The price paid is the first leaf `Rp` element after it whose class contains `headline-large`; the list price is the `Rp` element just before it. Nothing outside the block is read.
- `price_check`: the JSON-LD `Product.offers.price`.
- Stock: JSON-LD availability and a "Habis" label between the title and the price.
- Pack size: the JSON-LD description (`<name> <pack> tersedia di ASTRO!`), with the URL slug as fallback. Fresh items can state a range (`450-550gram`).
- No chips: each pack size is its own product and URL.
- The "install the app" overlay is dismissed with a 300 ms wait on product pages (2.5 s on the home page). `SETTLE_MS = 0`.

**Location**
- Read in the home page header (`Home, <name>, Jl. ...`). The run compares it with the last accepted reading. An optional expected label (a lowercase part of the saved address, such as its district) goes in `knowledge/config/local_settings.json` (personal: kept out of git) (first verified run 2026-10-09).

## History

### Overview (2026-10-04)
Extractor: `scripts/sites/astro.py` (built 2026-10-04). Daily runs read pinned products with it; weekly runs search with `scripts/pipeline/weekly_capture.py` and read product pages with the same extractor.

### Product page extractor (learned 2026-10-04)
- learned_on: 2026-10-04. Checked on 17 pinned pages: the DOM price equals the structured-data price on every one.
- Product block: starts at `<h1>` (the name). The price paid is the first leaf `Rp` element after it whose class contains `headline-large` (MUI class names are hashed, but the `MuiTypography-<variant>` part is stable). The crossed-out list price is the `Rp` element just before it in the same container (class `caption-tiny`, no strike-through style); a plain product has none. Recommendation rails below repeat `Rp` amounts, so nothing outside the block is read.
- Second price read: schema.org JSON-LD (`Product.offers.price`) is an independent source for `price_check`.
- Stock: JSON-LD `offers.availability` (`OutOfStock`), and a `Habis` label between the title and the price. An out-of-stock product still shows its price. The "Keranjang" button is not used: its text changes when the item is already in the cart.
- Pack size: the JSON-LD description ends `<name> <pack> tersedia di ASTRO!`; the URL slug ends `-<pack>-<id>` (`...-450-550gram-24120`) as a fallback. Fresh meat and produce can state a range (`450-550gram`).
- No chips (selectable pack options): each pack size is its own product and URL.
- Location: the saved address line is in the home page header (`Home, <name>, Jl. ...`), not on product pages, so `LOCATION_URL` is the home page. The collector compares it with the last accepted reading, or with an expected label if one is set.
- The "install the app" overlay (`Lanjut Disini`) is dismissed by `dismiss_popup(page)` before reading.

### Search results and product pages (notes up to 2026-10-05)
- Search method (since 2026-10-05): the weekly capture opens `https://www.astronauts.id/search?q=<term>&source=homepage` directly, with no popup or read-only input to work around. The older UI flow was: click the header search bar ("Cari produk disini") — typing into it directly via the automated `type` action did not register text (input stayed empty); clicking one of the "Pencarian Populer" suggestion chips (or the autocomplete dropdown entries that appear once a query is present) reliably navigates to `/search?q=<term>&source=homepage` with real results. If a chip for the exact keyword isn't available, click into the input first and try typing again before falling back to a chip.
- Tile reading: `scripts/pipeline/weekly_capture.py` reads the tiles (see its search_* functions). Background: page text on the search results page returns clean, reliable tile text in `<promo%>\n<price_list>\n<price_final>\n<sku_name>\n<pack size>\n<optional promo/badge text>` groups, in apparent rank order — verified 5 tiles against a screenshot, order matched. A tile with only a single `Rp<price>` line (no list price) has no active discount. Tile cards occasionally omit the pack-size line entirely (seen once) — confirm via the product page if it's a selection candidate.
- Tile link: product cards open at `/p/<slug>-<id>`, slug embeds the pack size (e.g. `telur-ayam-negeri-astro-farm-10butir-1722`) — useful to confirm pack size at a glance.
- Sponsored marker: none observed in this run's results.
- Quirks: after the organic tiles, the page appends a "Produk Terkait" carousel of unrelated bundles/other-category recommendations (e.g. vegetables, tempe) — stop counting organic results at that header, don't include it in the 25-tile capture.
- Location text in header: top shows delivery ETA (e.g. "25 Menit") plus the full saved address inline (e.g. "Home, <name>, Jl. <street>...") — no separate modal needed.
- Last verified: 2026-10-02
- Pop-up (2026-10-04): the home page can show an "install the app" overlay ("Lebih Untung Pakai Aplikasi") that blocks the search bar; click "Lanjut Disini" to continue on the web. The header search input is read-only: click it (it opens `/search?source=homepage` with an editable input), type, press Enter.
- Product links: `a[href*="/p/"]` (each card has two anchors, one empty); the slug ends in the pack size and an id (`...-250gram-25019`), which is the reliable pack size when the tile shows none. Strip the `?locationId=...&cartType=...` query string before pinning.
- Product page: schema.org JSON-LD gives name and price; the description reads `<name> <pack> tersedia di ASTRO!`.
