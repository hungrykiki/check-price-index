"""Segari (segari.id) extractor.

Contract: extract(page) is called on an already-loaded product page and returns a dict:
  name            product name as displayed (str)                       required
  price_final     price the shopper pays, number in IDR                  required
  price_list      crossed-out price before discount, or None
  price_check     the same price read a second, independent way, or None
  out_of_stock    True/False
  location_text   delivery location shown in the page header, or None

Also exposes extract_tiles(page, max_tiles=25) for search/category listing pages
(not used by collect_pinned.py, which only calls extract()).

Learned notes (selectors, quirks, how each field is read): knowledge/sites/segari.md
"""
import re
from urllib.parse import quote_plus

from lib.pricelib import parse_price
from lib.search import strip_query, wait_for_results

EXPECTED_LOCATION = None   # your saved address label as the header shows it, lowercase (e.g. "dikirim ke rumah"); None: the check reports "unverified" and asks
LOCATION_URL = "https://segari.id/products"    # a page that has the address header (PDPs do not)
SEARCH_URL = "https://segari.id/search?query={query}"      # weekly search; the parameter is query
BLOCKED_TEXT = []             # Segari renders prices without login; no extra markers needed.
SETTLE_MS = 0                          # extract() waits for the product and a stable price block itself
                              # Do NOT put "habis" here - the rails make it match everywhere.
OUT_OF_STOCK_TEXT = ["stok habis", "sold out"]   # matched inside the product section only

PRODUCT_SECTION = '[class*="ProductSection_productSection__"]'
SELECTORS = {
    "name": PRODUCT_SECTION + ' [class*="ProductSection_productName__"]',
    "price": PRODUCT_SECTION + ' [class*="ProductSection_discountedPrice__"]',
    "list_price": PRODUCT_SECTION + ' [class*="ProductSection_basePriceInfo__"]'
                  ' [class*="ProductSection_price__"]',
    "pack_size": PRODUCT_SECTION + ' [class*="ProductSection_productWeight__"]',
    "out_of_stock": PRODUCT_SECTION + ' [class*="OutOfStock"]',
    "location": '[class*="Header_addressInfo__"]',
}

# Listing-page (search / category) tile selectors.
TILE_SELECTORS = {
    "card": '[class*="ProductCard_productCard"]',
    "column": '[class*="my-masonry-grid_column"]',
    "name": '[class*="ProductCard_productNameV2"]',
    "pack_size": '[class*="ProductCard_productSellingUnitV2"]',
    "price": '[class*="ProductCard_productPriceNowV2"]',
    "list_price": '[class*="ProductCard_productPriceBefore"]',
    "discount": '[class*="ProductCard_discountPriceContainerV2"]',
    "constraint": '[class*="ProductCard_constraintText"]',
    "labels": '[class*="ProductCard_productLabelV2"]',
    "link": 'a[href*="/p/"]',
}
SPONSORED_TEXT = ["sponsored", "bersponsor", "iklan"]
RP_RE = re.compile(r"Rp\s?[\d][\d.,]*", re.I)


def _text(page, selector):
    if not selector:
        return None
    try:
        loc = page.locator(selector).first
        return loc.inner_text(timeout=3000) if loc.count() else None
    except Exception:
        return None


def _wait_for_product(page, timeout=12000):
    """Segari is a client-rendered React app: the product block appears well after
    domcontentloaded (collect_pinned only waits 1.5 s), so wait for it explicitly."""
    try:
        page.wait_for_selector(SELECTORS["price"], timeout=timeout, state="attached")
    except Exception:
        pass


def _section_text(page):
    """Visible text of the main product block, excluding the recommendation rails."""
    return _text(page, PRODUCT_SECTION) or ""


def _price_from_text(section_text):
    """Independent read: the first Rp amount in the product block is the price paid.

    Verified orderings:
      discounted  "Lihat S&K | Rp5.000 | 80% | Rp23.900 | <name>"   -> 5000
      plain       "1/5 | Rp16.900 | <name>"                         -> 16900
      sold out    "Stok Habis | Rp30.000 | Rp30.400 | <name>"       -> 30000
    """
    m = RP_RE.search(section_text or "")
    return parse_price(m.group(0)) if m else None


MIN_SPEND_RE = re.compile(r"minimal\s+(?:transaksi|belanja)\s*(?:Rp\s?)?([\d.,]+)", re.I)
QUOTA_RE = re.compile(r"kuota[^\n]*|maksimal\s+\d+\s*x[^\n]*", re.I)


def _read_gate(page, section_text):
    """Read a promo's conditions from its "Lihat S&K" dialog, if the product block has one.

    Returns {"gate_text": str|None, "gate_min_spend": number|None}. gate_min_spend is set only
    when the terms name a minimum basket spend (the promo price then needs that basket).
    A per-user quota alone is kept in gate_text but is not a spend gate. Never raises; the
    dialog is closed again so the next read is not affected.
    """
    none = {"gate_text": None, "gate_min_spend": None}
    if "lihat s&k" not in (section_text or "").lower():
        return none
    try:
        page.locator(PRODUCT_SECTION).get_by_text("Lihat S&K").first.click(timeout=3000)
        page.wait_for_selector('[role="dialog"]', timeout=4000)
        terms = page.locator('[role="dialog"]').last.inner_text(timeout=3000)
    except Exception:
        return none
    finally:
        try:
            page.keyboard.press("Escape")
            page.wait_for_timeout(300)
        except Exception:
            pass
    spend = MIN_SPEND_RE.search(terms)
    quota = QUOTA_RE.search(terms)
    parts = []
    if spend:
        parts.append(f"min spend Rp{spend.group(1).rstrip('.,')}")
    if quota:
        parts.append(quota.group(0).strip().rstrip("."))
    return {"gate_text": "; ".join(parts) or None,
            "gate_min_spend": parse_price(spend.group(1)) if spend else None}


def read_location(page):
    """Header delivery label on LOCATION_URL (collect_pinned loads it once per site)."""
    return _text(page, SELECTORS["location"])


def _out_of_stock(page, section_text):
    try:
        loc = page.locator(SELECTORS["out_of_stock"])
        if loc.count():
            return True
    except Exception:
        pass
    low = (section_text or "").lower()
    return any(t in low for t in OUT_OF_STOCK_TEXT)


def extract(page):
    _wait_for_product(page)
    section_text = _section_text(page)
    sel_price = parse_price(_text(page, SELECTORS["price"]))
    txt_price = _price_from_text(section_text)
    gate = _read_gate(page, section_text)
    return {
        "name": (_text(page, SELECTORS["name"]) or "").strip(),
        "price_final": sel_price if sel_price is not None else txt_price,
        "price_list": parse_price(_text(page, SELECTORS["list_price"])),
        "price_check": txt_price if sel_price is not None else None,
        "out_of_stock": _out_of_stock(page, section_text),
        "location_text": _text(page, SELECTORS["location"]),
        "pack_size_text": _text(page, SELECTORS["pack_size"]),   # "450 - 500 gram / pack"
        **gate,
    }


def extract_tiles(page, max_tiles=25):
    """Return up to max_tiles organic tiles from a search/category listing page.

    Rank is rebuilt from the masonry columns (DOM order is column-major). Each tile:
      rank, sponsored, name, pack_size_raw, price_final, price_list, discount_pct,
      constraint, labels, in_stock, url, capture_ref.
    """
    try:
        return page.evaluate(
            """([S, SPON, maxTiles]) => {
            const txt = (c, s) => { const e = c.querySelector(s); return e ? e.innerText.trim() : null; };
            const cols = [...document.querySelectorAll(S.column)]
                .map(col => [...col.querySelectorAll(S.card)]);
            let cards;
            if (cols.length && cols.some(c => c.length)) {
                cards = [];
                const deep = Math.max(...cols.map(c => c.length));
                for (let i = 0; i < deep; i++) for (const c of cols) if (c[i]) cards.push(c[i]);
            } else {
                cards = [...document.querySelectorAll(S.card)].sort((a, b) => {
                    const ra = a.getBoundingClientRect(), rb = b.getBoundingClientRect();
                    return (Math.round(ra.top / 100) - Math.round(rb.top / 100)) || (ra.left - rb.left);
                });
            }
            const out = [];
            for (const c of cards) {
                const name = txt(c, S.name);
                if (!name) continue;
                const body = (c.innerText || '').toLowerCase();
                const sponsored = SPON.some(t => body.includes(t));
                const link = c.querySelector(S.link);
                out.push({
                    sponsored: sponsored ? 'Y' : 'N',
                    name: name,
                    pack_size_raw: txt(c, S.pack_size),
                    price_final_raw: txt(c, S.price),
                    price_list_raw: txt(c, S.list_price),
                    discount_pct_raw: txt(c, S.discount),
                    constraint: txt(c, S.constraint),
                    labels: [...c.querySelectorAll(S.labels)].map(e => e.innerText.trim()),
                    in_stock: c.querySelectorAll('[class*="OutOfStock"]').length ? 'N' : 'Y',
                    url: link ? new URL(link.getAttribute('href'), location.origin).href : null,
                });
                if (out.length >= maxTiles) break;
            }
            return out;
        }""",
            [TILE_SELECTORS, SPONSORED_TEXT, max_tiles],
        )
    except Exception:
        return []


def tiles(page, max_tiles=25):
    """extract_tiles() with prices parsed to numbers and organic rank assigned."""
    rows, rank = [], 0
    for t in extract_tiles(page, max_tiles):
        if t["sponsored"] == "N":
            rank += 1
        pct = t.get("discount_pct_raw") or ""
        m = re.search(r"(\d+)\s*%", pct)
        rows.append({
            "rank": "" if t["sponsored"] == "Y" else rank,
            "sponsored": t["sponsored"],
            "sku_name": t["name"],
            "pack_size_raw": t.get("pack_size_raw") or "",
            "price_final": parse_price(t.get("price_final_raw")),
            "price_list": parse_price(t.get("price_list_raw")),
            "discount_pct": int(m.group(1)) if m else None,
            "promo_flag": "Y" if t.get("price_list_raw") else "N",
            "notes": t.get("constraint") or "",
            "labels": ", ".join(t.get("labels") or []),
            "in_stock": t["in_stock"],
            "capture_ref": t.get("url") or "",
        })
    return rows


# ---------------------------------------------------------------- weekly search
def search(page, query, max_tiles=12):
    """Open the site's search for `query` and return up to max_tiles organic tiles (contract: _template.py)."""
    page.goto(SEARCH_URL.format(query=quote_plus(query)), wait_until="domcontentloaded")
    wait_for_results(page, TILE_SELECTORS["card"])
    out = []
    for t in tiles(page, max_tiles):
        promo = (f"{t['discount_pct']}%" if t["discount_pct"] else "") + (f" {t['notes']}" if t["notes"] else "")
        out.append({"rank": t["rank"], "sponsored": t["sponsored"], "name": t["sku_name"],
                    "pack_options": t["pack_size_raw"], "price": t["price_final"], "price_list": t["price_list"],
                    "promo_text": promo.strip(), "in_stock": t["in_stock"], "url": strip_query(t["capture_ref"])})
    return out
