# Segari

Current behavior comes first. The dated findings under History are kept word for word for repairs; where they disagree with Current behavior, Current behavior wins.

## Current behavior
Checked 2026-10-05.

**Search (weekly capture)**
- Code: `search()` and `SEARCH_URL` in `scripts/sites/segari.py` (moved there from `weekly_capture.py` on 2026-10-09). Test it with `python3 scripts/tools/test_search.py <Company> --query "<keyword>"` or `--known-answer`.
- URL: `https://segari.id/search?query=<term>` (the parameter is `query`). Tiles are read by `segari.tiles()` (cards `[class*="ProductCard_productCard"]`).
- The grid is a 2-column masonry layout, so DOM order is not visual order; rank is rebuilt from the columns and is reliable to about one place.
- Tile link: `/p/<slug>`. The slug often does not match the displayed name; trust the rendered name.
- A tile shows a spend-gated promo as "Min. belanja ...".
- No sponsored marker seen.

**Product page (`scripts/sites/segari.py`)**
- CSS-module class names are hashed; match on the readable prefix: `[class*="Prefix_name__"]`.
- Price: `ProductSection_discountedPrice__` is the price paid; the list price is inside `ProductSection_basePriceInfo__` when there is a discount.
- `price_check`: a regex over the product section text (Segari has no JSON-LD or other second price source).
- Stock: read only inside the main product section; recommendation rails carry their own "Stok Habis" labels.
- Pack size: the page states a range ("450 - 500 gram / pack"); the collector checks that the pinned size lies inside it.
- Gated promos: `extract()` opens "Lihat S&K" and returns `gate_text` and `gate_min_spend`.

**Location**
- Read on `https://segari.id/products` (`LOCATION_URL`); product pages have no header. The run compares it with the last accepted reading (the delivery time after the label is ignored). An optional expected label goes in `knowledge/config/local_settings.json` (personal: kept out of git), lowercase, as the header shows it (for example `dikirim ke rumah`).
- Known limit: the header shows only the name of the saved address ("Rumah"), not the address itself, so if the address behind the same name changes, the check does not catch it. An expected label does not help either, because the name stays the same.
- On 2026-10-05 the weekly capture once read it as empty, so that run's location was unverified.

## History

### Search results (notes up to 2026-10-05)
## Search results (weekly capture)
- Search method: the weekly capture opens `https://segari.id/search?query=<term>` directly (since 2026-10-05; identical tiles to the typed flow on all 8 keywords). The typed flow was: click the search bar (routes to `/search`), then click the now-focused input and type the term, press Enter. A single click directly into the homepage search bar sometimes needs a second click once `/search` has loaded before the input accepts text.
- Tile reading: `scripts/pipeline/weekly_capture.py` reads the tiles (see its search_* functions). Background: page text on the search results page returns tile text reliably (name, pack size, price, promo %). Caveat: text/DOM order does **not** reliably match the visual 2-column grid order — verify high-rank items against a screenshot before trusting "rank" from text alone.
- Tile link: product tiles link to `/p/<slug>` (`a[href*="/p/"]` inside each product card; `scripts/sites/segari.py` extract_tiles() returns it as `url`). The slug often does not match the displayed name, so match tiles to links by card, not by slug.
- Sponsored marker: none observed in this run's results.
- Location text in header: top shows "Dikirim ke <Rumah label>" + ETA (e.g. "Hari ini 10-30 Menit Tiba"). Click the chevron next to it to reveal the full street address in a "Pilih Detail Pengiriman" modal (read-only check, then close — do not change).
- Quirks: house-brand items can carry steep promos (seen: 80% off) gated by a minimum basket spend and a daily per-user cap — check each item's "Lihat S&K" (terms) link before treating a striking price as the everyday price.
- Search flow (verified 2026-10-04): home page, click the search input (placeholder "Cari beragam kebutuhan harian"), then type into the visible input and press Enter.
- Last verified: 2026-10-04

### Product page extractor (learned 2026-10-02)
## Product page extractor (scripts/sites/segari.py)
- learned_on: 2026-10-02
  - Product URL shape: https://segari.id/p/<slug>. The slug often does NOT match the
    displayed name (/p/telur-ayam-negeri-curah renders "Telur Ayam Negeri Segari
    10 Butir"; /p/telur-ayam-negeri-15-butir renders "Telur Ayam Curah / kg").
    Always trust the rendered name, never the slug.
  - NO schema.org JSON-LD anywhere on the page, no __NEXT_DATA__, no price in the
    GTM dataLayer, and no <meta> price tag. So there is no second *source* for the
    price. price_check is therefore a second, independent *read path*: a regex over
    the product section's visible text (the first "Rp..." in that block is always the
    price paid). It does not depend on the hashed CSS-module class names, so a
    front-end reskin that breaks SELECTORS["price"] will show up as a disagreement
    instead of a silently wrong number. Verified identical on all 3 pages below.
  - React CSS-module class names are hashed ("ProductSection_productName__1iic5").
    The readable prefix is stable across deploys, the hash suffix is not, so every
    selector here matches on the prefix with [class*="Prefix_name__"].
  - CRITICAL stock quirk: the PDP appends recommendation rails ("Produk lainnya dari
    Segari", "Produk Serupa", "Paket Bundling") whose tiles carry their own
    "Stok Habis" overlays. The template's default whole-body text scan therefore
    reports a false out-of-stock on perfectly in-stock products (confirmed on
    /p/telur-ayam-negeri-curah: body contains "Stok Habis", the product itself is in
    stock). Stock is read ONLY inside the main product section, and preferentially
    from the dedicated overlay class *OutOfStock* on the main product image.
  - Price block: ProductSection_discountedPrice__ always holds the price paid, with
    or without a discount. ProductSection_basePriceInfo__ is empty when there is no
    discount and holds ProductSection_price__ (the crossed-out list price) when there
    is one. A separate badge shows the discount percentage.
  - PROMO GATING: Segari house-brand items can show very steep discounts (seen: Telur
    Ayam Negeri Segari 10 Butir at Rp5.000, 80% off Rp23.900) that are conditional on
    a minimum basket spend. The PDP hides the condition behind a "Lihat S&K" link; the
    search-result tile for the same product spells it out ("Min. belanja 119 RB").
    price_final here follows the contract and reports the displayed Rp5.000 with
    price_list Rp23.900 - treat such rows as promo, not as the everyday shelf price,
    and expect them to trip the QA drift check. extract_tiles() captures the
    "Min. belanja ..." text in "constraint" so listing captures keep the condition.
  - GATE READING (2026-10-03): extract() also opens "Lihat S&K" when the product block has
    it and returns gate_text (e.g. "min spend Rp119.000; Kuota promo maksimal 1x ...") and
    gate_min_spend (number, only when the terms name a minimum basket). Dialog markup:
    role="dialog", terms as plain lines ("Minimal transaksi Rp119.000 ..."). collect_pinned
    then keeps the displayed gated price in gated_price and uses the list price as the
    everyday price_final.
  - The PDP has NO delivery-address header at all (the address bar only exists on
    /, /products and /search). location_text is therefore normally None on product
    pages, which makes collect_pinned's location check inert for this
    site - the selector is kept in case Segari adds the header to the PDP.
    Header wording on listing pages: "Dikirim ke <label>" + ETA, e.g.
    "Dikirim ke Supermarket / Hari ini 25-45 Menit Tiba".
  - Listing pages lay tiles out in a 2-column MASONRY grid, so DOM order is
    column-major and does not match visual rank. extract_tiles() rebuilds rank by
    interleaving the masonry column containers. Checked against an independent
    geometric top/left sort of the bounding boxes: identical for all 38 "telur"
    tiles, but on "beras" two pairs swapped (ranks 3/4 and 7/8) because unequal card
    heights stagger the columns. So rank is reliable to about +/-1 for neighbours in
    the same visual band - confirm against a screenshot if exact rank matters.
  - No sponsored/"iklan" markers observed in search results on this date.
  - Pack size is a RANGE for fresh produce ("450 - 500 gram / pack", "240 - 250 gram
    / pack") while the product NAME carries the nominal size ("Bawang Merah Brebes
    250 gram"). scripts/pipeline/collect_pinned.py derives size from the name only, so:
      * names without a size ("Dada Ayam Boneless Frozen", "Ikan Dori Fillet") give
        size_ok = None -> the row is collected at confidence "low". Expected, not a bug.
      * several tracked_skus.csv rows pin the BOTTOM of Segari's range (245 g, 95 g,
        145 g) while the name says the nominal (250, 100, 150). sizes_match() has a
        1 % tolerance, so once a product_url is pinned for bawang merah / bawang putih
        / cabe merah / cabe rawit the row will be rejected as a size mismatch. Those
        pinned pack_size_value fields need the nominal number instead; that is in
        knowledge/config/tracked_skus.csv, not in this file.
  - Pack size is exposed as SELECTORS["pack_size"] for callers that want it; extract()
    deliberately returns name exactly as displayed and does not splice the size in.

- Location label (confirmed by the user 2026-10-04): the saved address shows "Dikirim ke <label>"; an expected label for this site is that label, lowercase. Earlier notes saying "Supermarket" are from a previously saved address.
