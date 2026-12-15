# Sayurbox

Current behavior comes first. The dated findings under History are kept word for word for repairs; where they disagree with Current behavior, Current behavior wins.

## Current behavior
Checked 2026-10-05.

**Search (weekly capture)**
- Code: `search()` and `SEARCH_URL` in `scripts/sites/sayurbox.py` (moved there from `weekly_capture.py` on 2026-10-09). Test it with `python3 scripts/tools/test_search.py <Company> --query "<keyword>"` or `--known-answer`.
- URL: `https://www.sayurbox.com/search?q=<term>` (the parameter is `q`). Tiles are `[data-testid^="qa_product_"]`; skip tiles whose link contains `cross_discovery_section` (the "Tersedia pada Pengiriman Besok" rail is not organic).
- Tile link: remove the query string, giving `https://www.sayurbox.com/product/<slug>-<id>`.
- A tile can hold several pack sizes ("4 Pcs, 6 Pcs +5 Lainnya") and shows only the default size's price. See every size's price with `weekly_capture.py chips <url>`.
- No sponsored marker seen.

**Product page (`scripts/sites/sayurbox.py`)**
- Selectors use only the app's `data-testid` attributes (`qa_page_product-detail`, `sb_text_qa_product_name`, `sb_text`, `sb_btn_variant_choose_button`). The `css-*` and `r-*` classes are generated; never use them.
- Price: in the block that holds the name, the first `sb_text` before the name without line-through is the price paid; the one with line-through is the list price.
- Chips: pack sizes are chips on one URL, and the URL never selects a chip, so `select_chip(page, label)` clicks it (labels compared with `norm_chip`). The selected chip is found from its computed colours (scoring in History). A grey chip is unavailable. Availability changes: "200 gr - Ekonomis" on cabai rawit merah was grey on 2026-10-02 and selectable on 2026-10-05.
- Pack options for the weekly run (`list_chips`): read from the chips' styling without clicking (2026-10-09). A greyed-out chip has an opaque fill equal to its border. Checked against clicking every chip on 19 pages: the same availability for every pack-size chip; bundle chips, which the clicking mode never checked, show as unavailable when greyed. `list_chips(page, prices=True)` still clicks every chip to read its price.
- Price and chip are read in one `page.evaluate`, after the price block text is stable.
- Grey is not the only sign of an unavailable chip (2026-10-28): six chips that looked available would not select on the product page (ikan dori 250 gram, wortel and tomat 500 gr - Ekonomis, timun 500 g, apel 500 g (Ekonomis)); the page stayed on its default chip. Not yet checked whether they were out of stock or slow to respond. The read step now marks such a chip not available in `chips.json`, so `candidates.md` shows it.
- `price_check`: the JSON-LD `lowPrice` when the product has a single offer, otherwise a regex over the price block text.
- Name: the displayed name. The line under it is free text (shrinkage "Nett" notes, origin notes) and is never used as a pack size.
- Stock: JSON-LD availability, the buy-button text, and sold-out wording in the price block. Not yet seen on a real sold-out page.
- `SETTLE_MS = 0`: `extract()` waits for the name and a stable price block itself.

**Location**
- Read on the home page (`LOCATION_URL`); the header reads "Dikirim ... ke <label>". The run compares it with the last accepted reading ("Hari ini" or "Besok" is ignored). An optional expected label goes in `knowledge/config/local_settings.json` (personal: kept out of git), lowercase.
- The address line appears 2 to 6 seconds after the header; until then it is reported as unknown. Product pages have no address widget.

## History

### Search results (notes up to 2026-10-05)
- Search method: type in the search bar at top of page, press Enter. URL becomes `/search?q=<term>&...`. The weekly capture opens `https://www.sayurbox.com/search?q=<term>` directly (since 2026-10-05; the typed flow only adds analytics parameters such as `search_referrer_page=home&section_source=search_search_bar`, checked on ayam, telur and cabe merah). If it stops returning tiles, repair the URL in `weekly_capture.py`.
- Tile reading: `scripts/pipeline/weekly_capture.py` reads the tiles (see its search_* functions). Background: page text on the search results page returns clean, reliable tile text in `Rp<price>\n<promo badge>\n<sku name>\n<pack size options>` groups, in apparent rank order — but it is flaky: the page has two `<main>` elements (a hidden/stale homepage one plus the real search-results one), and get_page_text sometimes grabs the wrong one, returning stale "Spesial Hari Ini" homepage content even after the real results have rendered (confirmed via screenshot). If get_page_text looks stale, use `read_page` (filter "all", no ref_id, max_chars 50000) instead — the real results tile grid is the *second* `main` in that output, with product links carrying `item_position=N&...&keyword=<term>` in the href, which doubles as a reliable rank signal.
- Tile link: strip the query string before pinning (`https://www.sayurbox.com/product/<slug>-<id>`). Product links carry the slug + `item_position` in the query string (e.g. `/product/<slug>?...&item_position=6&...&keyword=ayam`).
- Sponsored marker: none observed in this run's results (no "sponsored"/"iklan" label seen).
- Location text in header: top-left shows "Dikirim Hari ini / Besok" plus "ke <Rumah label>", e.g. "ke Rumah <name>".
- Quirks: a tile can bundle multiple pack sizes ("4 Pcs, 6 Pcs +5 Lainnya") showing only the default/cheapest size's price. To get a specific pack size's price (e.g. 10 pcs to match a spec), open the product page and click the pack-size tab — prices differ per size and may carry their own promo ("Harga WOW"). Search results also interleave a separate "Tersedia pada Pengiriman Besok" rail (own item_position 1-12, section_source=cross_discovery_section) mid-page — exclude it from the organic rank count, same as Astro's "Produk Terkait".
- Search flow (verified 2026-10-04 in the CDP Chrome, 1280 wide): home page, click `[data-testid="sb_link_search_bar_read_only"]` (a link, there is no input on the home page), then type into the visible input that appears on the search page and press Enter. Tiles are `[data-testid^="qa_product_"]`; skip any whose href contains `cross_discovery_section`.
- Last verified: 2026-10-04

### Product page extractor (learned 2026-10-02)
## Product page extractor (scripts/sites/sayurbox.py)
- learned_on: 2026-10-02 (rewritten the same day for the chip_label contract; the previous
    target-based design - extract(page, target=(value, unit)) + _select_variant - is gone,
    collect_pinned no longer passes a target. Old version kept in scripts/sites/backups/.)
  - Product URL shape: https://www.sayurbox.com/product/<slug>-<id>. The slug carries no
    variant information (see CHIPS below).
  - Sayurbox web is a React-NATIVE-for-web app: every element is a <div> with atomic
    generated classes ("css-175oi2r r-eqz5dr r-14lw9ot ..."). Those class names are
    useless as selectors. What IS stable is the data-testid attributes the app ships:
      qa_page_product-detail        PDP wrapper
      sb_text_qa_product_name       the product name (same string as <h1> and JSON-LD)
      sb_text                       EVERY text node wrapper (95+ per PDP)
      sb_btn_variant_choose_button  one per chip
      sb_btn_BUY_BUTTON / add_to_cart_single_variant / add_to_cart_multi_variant
      sb_link_location_picker       header delivery-address widget (NOT on the PDP)
      qa_product_<slug>             a product tile in a rail / listing (also how the
                                    /search?q=<term> page exposes its results - the search
                                    query parameter is `q`, NOT `query`)
    Everything here is anchored on those, never on a css-*/r-* class.
  - PRICE BLOCK: there is no dedicated price testid. The price block is the ancestor of
    sb_text_qa_product_name that contains an "Rp" amount (1 hop up on every page seen),
    and inside it the DOM order is always:
        [Maks N]  price-paid(20px)  [NN%(10px)]  [list-price(12px, line-through)]  NAME
        then the SUBTITLE line, then labels, then (sometimes) bundle rails.
    So: among the sb_text nodes BEFORE the name node, the first one without
    text-decoration line-through is the price paid, and the one WITH line-through is the
    crossed-out list price. Reading only the nodes before the name is deliberate: the
    bundle rail that follows ("Belanja Bundle, Lebih Hemat  Rp111.800  5%  Rp117.700")
    lives in the same block and would otherwise be picked up as a list price.
    Discount is also shown as a separate "12%" badge (not returned; price_list carries it).
  - CHIPS. A PDP can hold several pack sizes as chips ("250 gram | 500 gram |
    Bundle - 3 x Ikan Dori Fillet 250 gram | Bundle - 250 gram + Oatside Barista Blend 1 L";
    "4 Pcs | 6 Pcs | 10 pcs | 1 Kg | 10 pcs + 1L Ultra Full Cream | Bundle - 2 x 10 pcs |
    Buy 2 Get 3"). Every chip set seen on 2026-10-02 was a PACK SIZE or a bundle/tier offer.
    FLAVOUR chips were looked for and not found: Sayurbox models flavours as separate
    products with their own slug (cimory-yoghurt-stick-{mango,peach,blueberry}-40-gram-...,
    greenfields-susu-uht-{strawberry,chocolate}-..., per-flavour Indomie/Pop Mie slugs), so
    chip_label here is in practice always a size/bundle string - the code does not care
    either way, it returns whatever the selected chip says.
    * SELECTED-CHIP SIGNAL: the chip divs carry NO aria-selected/aria-pressed/data-state,
      no disabled attribute, always style="opacity: 1", and their class lists are generated
      (unselected chips happen to carry an extra atomic class, "r-123pntq" today -
      deliberately NOT used). What is reliable is the computed style. Three states were
      seen on 2026-10-02:
        selected     bg rgb(231, 243, 233), border rgb(17, 137, 37), label rgb(17, 137, 37)
        unselected   bg rgba(0, 0, 0, 0),   border rgb(208, 208, 208), label rgb(15, 23, 42)
        greyed out   bg rgb(208, 208, 208), border rgb(208, 208, 208), label rgb(51, 65, 85)
                     - "200 gr - Ekonomis" on cabai-rawit-merah-cnzbhqjv; a filled grey chip
                     that is NOT the selected one. Clicking it does not move the selection
                     (select_chip returns False and the page stays on "50 gram"), so grey
                     means unavailable; a row pinned to such a chip fails as a chip mismatch
                     instead of silently reporting another chip's price. Because its
                     background is opaque, "the chip with a non-transparent background" is
                     NOT a sufficient test on its own.
      _selected_index() therefore SCORES each chip and takes the single best one:
        +2 border colour == label colour  (the brand-green accent is applied to both; grey
                                           chips keep a slate label, so they do not score)
        +1 non-transparent background that differs from the border colour (tinted fill)
        +1 its (bg, border, label) triple is unique among the chips
      A clear winner needs >= 2 points and no tie; otherwise None (unknown) is returned
      rather than a guess, and a chip-pinned row then fails the chip check - the safe
      direction. Scores on the pages seen: selected chip 4, plain unselected 0 (or 1 when
      the page has only two chips, so both triples are unique), greyed-out chip 1.
    * NO DEEP LINK. Selecting a chip re-renders price/discount/subtitle CLIENT-SIDE ONLY:
      the URL never changes (verified by clicking "10 pcs" on telur-ayam-negeri-sayurbox-
      zhafofqp: price 10.500 -> 19.300, URL identical) and reloading that URL snaps back to
      the app's default chip. Deep-link attempts on ikan-dori-fillet-premium-jkiqzyrx
      (?variant=500 gram / ?variant=500-gram / ?sku=500gram / ?size=500+gram / #500-gram)
      ALL still opened on the default "250 gram" chip; appending /500-gram to the path gives
      a page with no product at all. Hence select_chip() exists and a pinned URL alone can
      never pin a variant.
    * The default chip is NOT always the first and NOT always the cheapest
      (telur-ayam-negeri-sayurbox-zhafofqp defaults to "4 Pcs" Rp10.500,
      telur-ayam-probiotik-sayurbox-blafkdsy defaults to its 2nd chip "10 pcs" Rp29.900).
    * select_chip(page, label): matches norm_chip(chip text) == norm_chip(label) - the same
      comparison collect_pinned uses on the value returned in chip_label - so pin the chip's
      own wording ("500 gram", "10 pcs", "Bundle - 2 x 10 pcs"); no size arithmetic is done,
      "500 gram" does NOT match a chip labelled "0.5 kg". If the wanted chip is already
      selected nothing is clicked (the re-render wait would just time out). After a click it
      polls the page (up to 5 s, 250 ms steps, re-reading the chips through the same
      _read_block/_selected_index pair extract() uses - one implementation of the selection
      rule, not a second copy inside a wait_for_function) until the selected-chip signal sits
      on the wanted LABEL (matched by label, not by index, so a re-ordered chip row cannot
      fool it) AND the price block's own innerText differs from the pre-click snapshot; if
      the block text stays identical - two chips may legitimately render the same price and
      subtitle - one second of a stable selected state is accepted instead. Zero/one chip, no matching
      label, an unclickable chip or a wait that times out are all no-ops returning False -
      a collector must not fail a run over a chip it could not select, and extract() then
      reports the chip that IS selected, so the row surfaces as a chip mismatch rather than
      a plausible wrong number.
    * PRICE AND CHIP ARE READ TOGETHER: _BLOCK_JS returns the prices, the name, the subtitle
      AND the chip styling in ONE page.evaluate, and extract() first waits (via
      _wait_block_stable) for two consecutive identical reads of the block text, so the
      returned price can never belong to a different render than the returned chip_label.
  - NAME: the displayed product name, with a pack size appended in parentheses
    ("Boneless Dada Ayam Ekonomis Sayurbox Value (500 gram)") ONLY when all of these hold:
      (a) the PDP has fewer than two chips - on a multi-chip PDP the size is the chip's
          business and chip_label carries it; putting it in `name` too would be chip text
          leaking into the name, which the contract forbids;
      (b) the displayed name has no size of its own;
      (c) the SUBTITLE line (the first sb_text node after the name) parses to a size AND
          reads like this product's catalogue variant name - name_score(name, subtitle) >=
          0.6 - AND contains none of the disclaimer wording in _DISCLAIMER_RE.
    Only the parsed size is appended, never raw subtitle text.
    WHY (c) is that strict: that subtitle slot is a free-text field Sayurbox fills with
    whatever it likes, and it is exactly where the SHRINKAGE DISCLAIMER lives -
    ikan-dori-fillet-laut-biru-iwedpxsn renders "Penyusutan 40 - 50% dari berat beku.
    Nett 125 gr" and ikan-dori-fillet-premium-jkiqzyrx "Penyusutan 20 - 30% dari berat beku.
    Nett 175 gr" there (both inside the price block, data-testid="sb_text", directly under
    the name). parse_size() finds "125 gr" in that string, so the pre-2026-10-02 code would
    have produced "Ikan Dori Fillet (125 gr)" - disclaimer text in the name AND a size that
    is neither chip. Other things seen in the same slot: an origin note on
    bawang-merah-ldepigal ("Asal Brebes/Bima/Nganjuk tergantung hasil panen"), a plain label
    when the field is empty (ikan-kembung-puket-kanasin-izakoody -> "Frozen"), and the real
    variant name on single-pack products (ultra-milk -> "Ultra Milk UHT Low Fat Chocolate
    1 liter"). Rule (c) keeps the first three out and lets the last one through.
    CONSEQUENCE while knowledge/config/tracked_skus.csv still has chip_label blank: on a multi-chip
    pinned row collect_pinned finds no size in `name`, so it records "pack size not
    verifiable from page name" plus "page has chips (selected '<chip>') but the pin has no
    chip_label" and marks the row low confidence instead of failing it. The price filed is
    the app's DEFAULT chip's price, which for e.g. the pinned 10-pcs telur row is the 4-pcs
    price. Filling chip_label in tracked_skus.csv is what makes those rows exact - that is
    the hand-off this rewrite was made for.
  - JSON-LD: every PDP has ~10 ld+json blocks (WebSite, Organization, MobileApplication,
    BreadcrumbList, FAQ..., and Product twice, identical). The Product block's offers are
    an AggregateOffer over ALL chips - priceCurrency/lowPrice/highPrice/offerCount -
    never a single price. So JSON-LD is a usable independent price source ONLY when
    offerCount == 1 (or lowPrice == highPrice): bumbu-racik-ayam-goreng-indofood-jhryjced
    gives low=high=2100 == the displayed Rp2.100. On a multi-chip page lowPrice is the
    cheapest chip and would disagree with the displayed default (29.900 vs low 20.800
    on the probiotik page), which would wrongly trip qa_checks' disagreement/layout rule.
    price_check therefore is:
      * JSON-LD lowPrice            when the offer is single (true second source)
      * else a regex over the price block's own visible text (second read PATH, does not
        depend on the testid/style logic above) - same idea as the Segari extractor
      * forced to the JSON-LD lowPrice if price_final falls OUTSIDE
        [lowPrice, highPrice], i.e. the selector picked up something that is not one of
        this product's prices - that is exactly when we want the row flagged.
  - STOCK: no sold-out product could be found on the live site on 2026-10-02 (search and
    the Protein category returned no "habis" tile at all), so OOS handling is written
    from the structures that are present but is UNVERIFIED on a real sold-out PDP.
    It uses (a) schema.org availability from the Product JSON-LD, (b) OOS wording in the
    buy-button text, (c) OOS wording inside the price block before the name. A
    whole-body scan is deliberately NOT used: PDPs append "Cocok Dibeli Barengan" /
    "Produk Serupa Lainnya" rails whose tiles can carry their own sold-out overlays, and
    the subtitle slot after the name is not scanned either (free text, see NAME).
  - LOCATION: the PDP header has NO address widget - only a read-only search bar
    ("Cari lebih banyak di Besok..."). sb_link_location_picker exists on the homepage
    (absent on the PDP and, in a fresh Playwright tab, on /search too), where the header
    reads "Cari lebih banyak di Besok... / Dikirim Besok / ke Rumah <name> / 18" for the
    address currently saved in the user's Chrome (their own label); nothing was
    changed or entered here. So location_text is normally None on product pages and
    collect_pinned's location check is inert for this site
    (location_ok = null); the selector is kept so a wrong address is still caught if
    Sayurbox ever puts the widget on the PDP.
    The address line inside the picker is fetched ASYNCHRONOUSLY: for the first ~2-6 s the
    element renders only the delivery day ("Dikirim Besok") and no address. Returning that
    half-rendered text would make the location check miss and mark the whole site "blocked",
    so _location() returns the text only once the "ke <address>" line is present and
    returns None otherwise (None = unknown = check skipped, which is the safe direction).
  - Listing pages render only a handful of tiles at a time (virtualised list; scrolling
    did not add tiles on 2026-10-02), so this file does NOT implement listing/tile
    extraction - unlike segari.py there is no extract_tiles() here.
  - Lazy loading: the PDP is client-rendered; the name/price block appears after
    domcontentloaded, later than collect_pinned's fixed 1.5 s wait, so extract() waits
    for sb_text_qa_product_name explicitly.
  - NOT COVERED / not verified: a real out-of-stock PDP (see above); bundle and
    "Buy 2 Get 3" / "Clearance Sale" / "Beli 3 Lebih Murah" tier chips are returned in
    chip_label like any other chip but their label is a marketing string, so pinning them
    means copying that string verbatim; a PDP where more than one chip looks selected or
    none does (chip_label None, chip-pinned rows then fail the chip check); pages behind a
    login wall (the user's Chrome is logged in, so a logged-out PDP was never seen).
