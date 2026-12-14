"""Extractor template. Copy to scripts/sites/<site>.py (lowercase, no spaces: segari.py,
sayurbox.py) and fill in. Written and maintained by the site-extractor agent.

Contract: extract(page) is called on an already-loaded product page and returns a dict:
  name            product name as displayed (str)                       required
  price_final     price the shopper pays, number in IDR                  required
  price_list      crossed-out price before discount, or None
  price_check     the same price read a second, independent way (e.g. JSON-LD), or None.
                  If it differs from price_final the row is flagged low confidence.
  out_of_stock    True/False
  location_text   delivery location shown in the page header, or None
  pack_size_text  the pack size as the PAGE states it ("450 - 500 gram / pack", "150 g"), or None.
                  collect_pinned checks the pinned size against it, so return it whenever the page has
                  it. Leave "Nett ..." (defrosted) weights out; they are ignored if present.
  chip_label      text of the currently SELECTED chip (a selectable option such as a size or a
                  flavor), or None if the product has no chips. A pin with a chip_label is only
                  accepted when this matches it (case, spaces and punctuation ignored).

Weekly search: search(page, query, max_tiles=12) opens the site's own search for `query` (SEARCH_URL) and
returns up to max_tiles organic tiles in rank order, each a dict:
  rank, sponsored ("Y"/"N"), name, pack_options (size text on the tile), price, price_list, promo_text,
  url (absolute product URL, query string removed: lib.search.strip_query), optional in_stock and raw.
Wait for the tiles with lib.search.wait_for_results(page, <tile selector>); skip rails that are not organic
results. A page that loads but yields no usable tiles is reported as a "layout" failure.

Optional: define select_chip(page, label) to click the chip with that label before extract() runs.
Without it, the page must already show the pinned chip (for example because the URL encodes it).
Keep chip text out of `name`, and keep disclaimers (for example shrinkage notes) out of both.

Learned notes (selectors, quirks, how each field is read) go in knowledge/sites/<site>.md, not here:
keep this docstring to the contract above. The agent keeps that file current, with learned_on dates.
"""
from lib.pricelib import jsonld_product, parse_price

EXPECTED_LOCATION = None      # lowercase substring of the header text when the address is right
SEARCH_URL = None             # the site's search page with {query}, e.g. "https://site/search?q={query}"
LOCATION_URL = None           # a page that shows the delivery address (PDPs often do not); with
                              # read_location(page) below, collect_pinned checks it once per site
BLOCKED_TEXT = []             # extra visible-text markers of a login wall or CAPTCHA
# SETTLE_MS = 0         # optional: fixed wait after page load (default 1500); set lower only if extract() waits for the page itself
OUT_OF_STOCK_TEXT = ["habis", "stok kosong", "sold out"]
SELECTORS = {                 # CSS selectors; None means "not found yet"
    "name": None,
    "price": None,
    "list_price": None,
    "location": None,
    "selected_chip": None,    # the active/selected chip, if the site has chips
}


def _text(page, selector):
    if not selector:
        return None
    try:
        loc = page.locator(selector).first
        return loc.inner_text(timeout=3000) if loc.count() else None
    except Exception:
        return None


def read_location(page):
    return _text(page, SELECTORS["location"])


def extract(page):
    ld = jsonld_product(page.content())
    sel_price = parse_price(_text(page, SELECTORS["price"]))
    body = ""
    try:
        body = page.inner_text("body").lower()
    except Exception:
        pass
    return {
        "name": (_text(page, SELECTORS["name"]) or ld.get("name") or _text(page, "h1") or "").strip(),
        "price_final": sel_price if sel_price is not None else ld.get("price"),
        "price_list": parse_price(_text(page, SELECTORS["list_price"])),
        "price_check": ld.get("price") if sel_price is not None else None,
        "out_of_stock": bool(ld.get("out_of_stock")) or any(t in body for t in OUT_OF_STOCK_TEXT),
        "location_text": _text(page, SELECTORS["location"]),
        "chip_label": _text(page, SELECTORS.get("selected_chip")),
    }
