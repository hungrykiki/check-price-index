"""Astro (astronauts.id) extractor.

Contract: extract(page) is called on an already-loaded product page and returns a dict, as described in
_template.py: name, price_final, price_list, price_check, out_of_stock, location_text, pack_size_text.
Astro has no chips (selectable pack options), so chip_label is always None.

Also defines dismiss_popup(page) (the "install the app" overlay) and read_location(page).

Learned notes (selectors, quirks, how each field is read): knowledge/sites/astro.md
"""
import json
import re
from urllib.parse import quote_plus

from lib.pricelib import jsonld_product, parse_price
from lib.search import strip_query, wait_for_results

EXPECTED_LOCATION = None   # a lowercase part of your saved address (e.g. its district); personal, so not in git. None: the check reports "unverified" and asks
LOCATION_URL = "https://www.astronauts.id/"    # the address is in the home page header, not on product pages
SEARCH_URL = "https://www.astronauts.id/search?q={query}&source=homepage"   # weekly search
BLOCKED_TEXT = []
SETTLE_MS = 0                                  # extract() waits for the title and price itself, so no fixed wait after load
OUT_OF_STOCK_TEXT = ["habis"]                  # the label under the title, read from the product block only

# One pass in the page. The product block starts at <h1>; the price paid is the first
# "headline-large" Rp element after it, and the crossed-out list price is the Rp element just before it
# in the same container. Recommendation rails further down repeat Rp amounts, so nothing outside the
# block is read.
_BLOCK_JS = """() => {
    const h1 = document.querySelector('h1');
    if (!h1) return null;
    const leaf = e => e.children.length === 0 && /^\\s*Rp\\s?[\\d.]+\\s*$/.test(e.textContent);
    const after = [...document.querySelectorAll('p,span')].filter(e => h1.compareDocumentPosition(e) & Node.DOCUMENT_POSITION_FOLLOWING);
    const price = after.find(e => leaf(e) && String(e.className).includes('headline-large'));
    let list = null;
    if (price) {
        const siblings = [...price.parentElement.querySelectorAll('p,span')].filter(leaf);
        for (let i = siblings.indexOf(price) - 1; i >= 0; i--) { list = siblings[i].textContent.trim(); break; }
    }
    const beforePrice = price ? after.slice(0, after.indexOf(price)) : [];
    return {name: h1.innerText.trim(), price: price ? price.textContent.trim() : null, list: list,
            labels: beforePrice.map(e => e.textContent.trim()).filter(Boolean)};
}"""


def dismiss_popup(page, timeout=2500):
    """Astro shows an "install the app" overlay that blocks the search bar; "Lanjut Disini" continues on the web.
    The overlay is rare on product pages and does not hide the price, so extract() passes a short timeout."""
    try:
        page.get_by_text("Lanjut Disini").first.click(timeout=timeout)
        page.wait_for_timeout(600)
    except Exception:
        pass


def _wait_for_product(page, timeout=12000):
    """The product block is client-rendered: wait for the title, then a moment for the price."""
    try:
        page.wait_for_selector("h1", timeout=timeout, state="attached")
        page.wait_for_selector('[class*="headline-large"]', timeout=4000, state="attached")
    except Exception:
        pass


def _pack_size(page, html):
    """'450-550gram' from the structured data description ('<name> <pack> tersedia di ASTRO!'),
    else from the end of the URL slug ('...-450-550gram-24120')."""
    for blob in re.findall(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', html, re.S | re.I):
        try:
            data = json.loads(blob)
        except ValueError:
            continue
        description = data.get("description", "") if isinstance(data, dict) and data.get("@type") == "Product" else ""
        found = re.search(r"\s(\d[\d.,\-]*\s?(?:gram|gr|kg|butir|pack|pcs|ml|l))\s+tersedia", description, re.I)
        if found:
            return found.group(1)
    slug = re.search(r"-(\d[\d.,\-]*(?:gram|kg|butir|pack|pcs|ml|l))-\d+/?$", page.url.split("?")[0])
    return slug.group(1) if slug else None


def read_location(page):
    """The saved delivery address line in the home page header (collect_pinned loads LOCATION_URL once per site)."""
    dismiss_popup(page)
    try:
        body = page.inner_text("body")
    except Exception:
        return None
    return next((l.strip() for l in body.splitlines() if "Jl." in l or l.strip().startswith("Home,")), None)


def extract(page):
    dismiss_popup(page, timeout=300)
    _wait_for_product(page)
    block = page.evaluate(_BLOCK_JS) or {}
    html = page.content()
    ld = jsonld_product(html)
    price_dom = parse_price(block.get("price"))
    return {
        "name": (block.get("name") or ld.get("name") or "").replace("\xa0", " ").strip(),
        "price_final": price_dom if price_dom is not None else ld.get("price"),
        "price_list": parse_price(block.get("list")),
        "price_check": ld.get("price") if price_dom is not None else None,      # structured data: an independent read
        "out_of_stock": bool(ld.get("out_of_stock")) or any(
            l.lower() in OUT_OF_STOCK_TEXT for l in block.get("labels", [])),
        "location_text": None,
        "chip_label": None,
        "pack_size_text": _pack_size(page, html),
    }


# ---------------------------------------------------------------- weekly search
_TILE_LINK = 'a[href*="/p/"]'
_TILE_JS = """() => [...document.querySelectorAll('a[href*="/p/"]')].map(a =>
    ({href: a.getAttribute('href'), t: a.innerText.split('\\n').map(s => s.trim()).filter(Boolean)}))
    .filter(x => x.t.length)"""


def search(page, query, max_tiles=12):
    """Open the site's search for `query` and return up to max_tiles organic tiles (contract: _template.py)."""
    page.goto(SEARCH_URL.format(query=quote_plus(query)), wait_until="domcontentloaded")
    wait_for_results(page, _TILE_LINK)
    seen, tiles = set(), []
    for item in page.evaluate(_TILE_JS):
        url = strip_query("https://www.astronauts.id" + item["href"])
        if url in seen:                            # every card has two anchors
            continue
        seen.add(url)
        lines = item["t"]
        prices = [parse_price(l) for l in lines if l.startswith("Rp")]
        text = [l for l in lines if not l.startswith("Rp") and not re.fullmatch(r"\d+%", l)]
        pack = next((l for l in text[1:] if re.fullmatch(
            r"[\d.,]+\s?(gram|gr|g|kg|butir|pack|pcs|ml|l|ikat|liter)", l, re.I)), "")
        tiles.append({"rank": len(tiles) + 1, "sponsored": "N", "name": (text[0] if text else "").replace("\xa0", " "),
                      "pack_options": pack, "price": prices[-1] if prices else None,
                      "price_list": prices[0] if len(prices) > 1 else None,
                      "promo_text": next((l for l in lines if re.fullmatch(r"\d+%", l)), ""),
                      "url": url, "raw": " | ".join(lines)})
        if len(tiles) >= max_tiles:
            break
    return tiles
