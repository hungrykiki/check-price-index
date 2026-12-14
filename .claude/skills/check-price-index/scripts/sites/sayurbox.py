"""Sayurbox (sayurbox.com) extractor.

Contract: extract(page) is called on an already-loaded product page and returns a dict:
  name            product name as displayed (str)                       required
  price_final     price the shopper pays, number in IDR                  required
  price_list      crossed-out price before discount, or None
  price_check     the same price read a second, independent way, or None
  out_of_stock    True/False
  location_text   delivery location shown in the page header, or None
  chip_label      text of the currently SELECTED chip (pack-size option), or None when the
                  PDP has no chips / only one chip / the selected one cannot be told apart

Also defines select_chip(page, label): clicks the chip whose label matches `label`
(case/space/punctuation-insensitive, i.e. pricelib.norm_chip) and waits for the price block
to settle before returning. collect_pinned calls it before extract() when the pinned row
carries a chip_label. It is a safe no-op on a PDP with zero or one chip and never raises.

Learned notes (selectors, quirks, how each field is read): knowledge/sites/sayurbox.md
"""
import json
import re
from urllib.parse import quote_plus

from lib.pricelib import name_score, norm_chip, parse_price, parse_size
from lib.search import strip_query, wait_for_results

EXPECTED_LOCATION = None   # your saved address label, lowercase (e.g. "rumah"); personal, so not in git. None: the check reports "unverified" and asks
LOCATION_URL = "https://www.sayurbox.com/"   # the picker is on the home page, not on PDPs
SEARCH_URL = "https://www.sayurbox.com/search?q={query}"   # weekly search; the parameter is q
BLOCKED_TEXT = []                      # guest/logged-in PDPs render prices; no extra markers.
SETTLE_MS = 0                          # extract() waits for the product and a stable price block itself
                                       # Do NOT add bare "habis" - the rails would match it.
OUT_OF_STOCK_TEXT = ["stok habis", "stok kosong", "sold out", "tidak tersedia",
                     "beri tahu saya", "habis"]   # matched in the price block / buy button only

SELECTORS = {
    "page": '[data-testid="qa_page_product-detail"]',
    "name": '[data-testid="sb_text_qa_product_name"]',
    "text_node": '[data-testid^="sb_text"]',
    "chip": '[data-testid="sb_btn_variant_choose_button"]',
    "buy_button": '[data-testid="sb_btn_BUY_BUTTON"], [data-testid^="add_to_cart"]',
    "location": '[data-testid="sb_link_location_picker"]',
    # No selector can express these; see the docstring:
    "price": None,          # price block is found by walking up from "name" (_BLOCK_JS)
    "list_price": None,     # distinguished from the price paid by line-through styling
    "selected_chip": None,  # chips carry no selected attribute/class: computed style only
}

RP_RE = re.compile(r"Rp\s?\d[\d.,]*", re.I)

# Wording that must never reach `name`: shrinkage/nett notes and origin caveats that
# Sayurbox renders in the subtitle slot right under the product name.
_DISCLAIMER_RE = re.compile(
    r"penyusut|susut|\bnett?o?\b|berat bersih|estimasi|asal\b|tergantung|hasil panen|"
    r"dapat berbeda|kurang lebih", re.I)
_SUBTITLE_NAME_SCORE = 0.6   # how much the subtitle must look like this product's own name

# One pass in the page: prices, name, subtitle, chip styling and buy button together, so a
# returned price can never belong to a different render than the returned chip_label.
_BLOCK_JS = """(S) => {
    const nameEl = document.querySelector(S.name);
    if (!nameEl) return null;
    let blk = nameEl, hops = 0;
    while (blk && hops < 4 && !/Rp\\s?\\d/.test(blk.innerText || '')) { blk = blk.parentElement; hops++; }
    if (!blk) blk = nameEl.parentElement;
    const nodes = [...blk.querySelectorAll(S.text_node)];
    const idx = nodes.indexOf(nameEl);
    const before = idx > 0 ? nodes.slice(0, idx) : [];
    const after = idx >= 0 ? nodes.slice(idx + 1) : [];
    let paid = null, listed = null;
    for (const e of before) {
        const t = (e.textContent || '').trim();
        if (!/Rp\\s?\\d/.test(t)) continue;
        const strike = getComputedStyle(e).textDecorationLine.includes('line-through');
        if (strike) { if (listed === null) listed = t; }
        else if (paid === null) paid = t;
    }
    const pre = before.map(e => (e.textContent || '').trim());
    const chips = [...document.querySelectorAll(S.chip)].map(c => {
        const cs = getComputedStyle(c);
        const inner = c.querySelector('*');
        return {
            text: (c.innerText || '').trim(),
            bg: cs.backgroundColor,
            border: cs.borderColor,
            fg: inner ? getComputedStyle(inner).color : cs.color,
        };
    });
    return {
        name: nameEl.innerText.trim(),
        subtitle: after.length ? (after[0].textContent || '').trim() : null,
        price_final_raw: paid,
        price_list_raw: listed,
        discount_raw: pre.find(t => /^\\d+\\s*%$/.test(t)) || null,
        pre_text: pre.join(' | '),
        chips: chips,
        block_text: (blk.innerText || '').trim(),
        buy_text: [...document.querySelectorAll(S.buy_button)]
                    .map(b => (b.innerText || '').trim()).join(' | '),
    };
}"""

# The price block's own text, recomputed from scratch - used to detect the post-click
# re-render and to check the block has stopped changing before it is read.
_BLOCK_TEXT_JS = """(S) => {
    const nameEl = document.querySelector(S.name);
    if (!nameEl) return '';
    let blk = nameEl, hops = 0;
    while (blk && hops < 4 && !/Rp\\s?\\d/.test(blk.innerText || '')) { blk = blk.parentElement; hops++; }
    return ((blk || nameEl).innerText || '').trim();
}"""

_CLICK_POLLS = 20        # 20 x 250 ms = 5 s to wait for a clicked chip to take effect
_CLICK_POLL_MS = 250
_STABLE_POLLS = 4        # 4 x 250 ms of an unchanged block text counts as "settled"


def _text(page, selector):
    if not selector:
        return None
    try:
        loc = page.locator(selector).first
        return loc.inner_text(timeout=3000) if loc.count() else None
    except Exception:
        return None


def _wait_for_product(page, timeout=12000):
    """Client-rendered PDP: the name/price block lands after collect_pinned's 1.5 s wait."""
    try:
        page.wait_for_selector(SELECTORS["name"], timeout=timeout, state="attached")
    except Exception:
        pass


def _wait_block_stable(page, tries=8, gap=250):
    """Return once two consecutive reads of the price block text agree.

    Guards against reading half of a chip re-render (price from the old chip, chip styling
    from the new one). Gives up silently - a stale read is still better than an exception.
    """
    last = None
    for _ in range(tries):
        try:
            now = page.evaluate(_BLOCK_TEXT_JS, SELECTORS)
        except Exception:
            return
        if now and now == last:
            return
        last = now
        page.wait_for_timeout(gap)


def _read_block(page):
    try:
        return page.evaluate(_BLOCK_JS, SELECTORS) or {}
    except Exception:
        return {}


def _alpha(color):
    """Alpha channel of a computed CSS colour; 0 for rgba(0, 0, 0, 0) / 'transparent'."""
    m = re.search(r"rgba?\(([^)]+)\)", color or "")
    if not m:
        return 0.0 if not color or color == "transparent" else 1.0
    parts = [p.strip() for p in m.group(1).split(",")]
    if len(parts) > 3:
        try:
            return float(parts[3])
        except ValueError:
            return 1.0
    return 1.0


def _selected_index(chips):
    """Index of the selected chip, or None when it cannot be told apart.

    Scores the computed styling of every chip (accent colour on border+label, tinted fill,
    unique style signature) and returns the single clear winner; a tie or a weak best score
    gives None, never a guess. See the SELECTED-CHIP SIGNAL note in the docstring for the
    three chip states this has to separate - in particular the greyed-out chip, which also
    has an opaque background.
    """
    if not chips or len(chips) < 2:
        return None
    sigs = [(c.get("bg"), c.get("border"), c.get("fg")) for c in chips]
    scores = []
    for i, c in enumerate(chips):
        bg, border, fg = sigs[i]
        score = 0
        if border and fg and border == fg:          # brand accent on border and label
            score += 2
        if _alpha(bg) > 0.02 and bg != border:      # tinted fill, not a flat grey chip
            score += 1
        if sigs.count(sigs[i]) == 1:                # styled unlike every other chip
            score += 1
        scores.append(score)
    best = max(scores)
    if best < 2 or scores.count(best) != 1:
        return None
    return scores.index(best)


def _selected_matches(chips, want):
    """Is the chip currently selected the one whose normalised label is `want`?"""
    index = _selected_index(chips)
    return index is not None and norm_chip(chips[index].get("text")) == want


def _chip_label(block):
    """The selected chip's own text, or None (no chips / single chip / undecidable)."""
    chips = block.get("chips") or []
    index = _selected_index(chips)
    if index is None:
        return None
    label = (chips[index].get("text") or "").strip()
    return label or None


def select_chip(page, label):
    """Click the chip whose label matches `label` and wait for the price block to settle.

    Matching is norm_chip-based (case, spaces and punctuation ignored), the same comparison
    collect_pinned applies to the chip_label extract() returns. Returns True when the wanted
    chip ends up selected. Every other path - no chips, a single chip, no matching label, an
    unclickable chip, a wait that times out - is a silent no-op returning False, leaving the
    page on the app's default chip; extract() then reports whatever is actually selected.
    """
    want = norm_chip(label)
    if not want:
        return False
    _wait_for_product(page)
    _wait_block_stable(page)
    block = _read_block(page)
    chips = block.get("chips") or []
    if len(chips) < 2:
        return False
    index = next((i for i, c in enumerate(chips) if norm_chip(c.get("text")) == want), None)
    if index is None:
        return False
    if _selected_matches(chips, want):
        return True                        # already selected: clicking would not re-render
    before = block.get("block_text") or ""
    try:
        page.locator(SELECTORS["chip"]).nth(index).click(timeout=5000)
    except Exception:
        return False
    selected_since = None
    for poll in range(_CLICK_POLLS):
        try:
            page.wait_for_timeout(_CLICK_POLL_MS)
        except Exception:
            return False
        now = _read_block(page)
        if not _selected_matches(now.get("chips") or [], want):
            selected_since = None
            continue
        if (now.get("block_text") or "") != before:
            _wait_block_stable(page)       # the price re-rendered: let it settle
            return True
        if selected_since is None:         # chip is selected but the block text is
            selected_since = poll          # unchanged - two chips can render the same
        elif poll - selected_since >= _STABLE_POLLS:
            return True
    return False


def _jsonld_offer(html):
    """Return {'name','low','high','count','out_of_stock'} from the Product JSON-LD.

    Sayurbox always uses an AggregateOffer, so low/high/count are kept instead of a
    single price (pricelib.jsonld_product only exposes lowPrice).
    """
    for m in re.finditer(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', html or "", re.S | re.I):
        try:
            node = json.loads(m.group(1).strip())
        except (ValueError, TypeError):
            continue
        if not isinstance(node, dict):
            continue
        types = node.get("@type") if isinstance(node.get("@type"), list) else [node.get("@type")]
        if "Product" not in types:
            continue
        offers = node.get("offers") or {}
        if isinstance(offers, list):
            offers = offers[0] if offers else {}
        low = parse_price(offers.get("lowPrice", offers.get("price")))
        high = parse_price(offers.get("highPrice", offers.get("price")))
        try:
            count = int(str(offers.get("offerCount", "1")).strip() or 1)
        except ValueError:
            count = 1
        avail = str(offers.get("availability", "")).lower()
        return {"name": node.get("name"), "low": low, "high": high if high is not None else low,
                "count": count, "out_of_stock": "outofstock" in avail or "soldout" in avail}
    return {}


def _first_rp(text):
    """Independent read path: the first Rp amount shown before the product name is
    always the price paid (the crossed-out one comes after it in DOM order)."""
    m = RP_RE.search(text or "")
    return parse_price(m.group(0)) if m else None


def _display_name(block, ld):
    """Displayed product name, plus the pack size in parentheses on single-pack PDPs only.

    Never includes chip text (multi-chip PDPs get no suffix: chip_label carries the size)
    and never includes subtitle text - only a size parsed out of a subtitle that reads like
    this product's catalogue variant name and carries no disclaimer wording. See NAME in the
    docstring for the strings this keeps out ("Penyusutan 40 - 50% ... Nett 125 gr",
    "Asal Brebes/Bima/Nganjuk tergantung hasil panen", "Frozen").
    """
    name = (block.get("name") or ld.get("name") or "").strip()
    if not name or parse_size(name):
        return name
    if len(block.get("chips") or []) >= 2:
        return name
    subtitle = (block.get("subtitle") or "").strip()
    if not subtitle or _DISCLAIMER_RE.search(subtitle):
        return name
    if name_score(name, subtitle) < _SUBTITLE_NAME_SCORE:
        return name
    size = parse_size(subtitle)
    if not size:
        return name
    value, unit = size
    shown = int(value) if float(value).is_integer() else value
    return f"{name} ({shown} {unit})"


def _location(page):
    """Header delivery address, or None while only the delivery day has rendered.

    Never return a half-rendered picker: a text without the "ke <address>" line would not
    contain EXPECTED_LOCATION and collect_pinned would report the site as blocked.
    """
    text = _text(page, SELECTORS["location"])
    if not text:
        return None
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    address = [ln for ln in lines if ln.lower().startswith("ke ")]
    return text.strip() if address else None


def read_location(page):
    """Header delivery address on LOCATION_URL (collect_pinned loads it once per site)."""
    return _location(page)


def _chip_available(chip):
    """False for a greyed-out chip: an opaque fill the same colour as its border (rgb(208, 208, 208) on
    2026-10-02). The selected chip has a tinted fill that differs from its border; an available one has
    no fill. See the SELECTED-CHIP SIGNAL note."""
    bg = chip.get("bg")
    return not (_alpha(bg) > 0.02 and bg == chip.get("border"))


def list_chips(page, prices=False):
    """Every pack-size option on the loaded product page, for choosing which one to pin.

    Returns [{"label", "selectable", "price_final", "price_list"}]. A chip the page greys out
    ("200 gr - Ekonomis" when unavailable) is not selectable.
    prices=False (the default, used by the weekly run): reads the options and their availability from
    the chips' styling without clicking; only the chip already selected gets a price. Fast.
    prices=True: clicks every option to read its price (about 1 s per option). Bundle and tier offers
    are listed without a price. Leaves the last chip selected."""
    _wait_for_product(page)
    _wait_block_stable(page)
    if not prices:
        block = _read_block(page)
        chips = block.get("chips", [])
        selected = _selected_index(chips)
        data = extract(page) if selected is not None else {}
        return [{"label": c["text"], "selectable": _chip_available(c),
                 "price_final": data.get("price_final") if i == selected else None,
                 "price_list": data.get("price_list") if i == selected else None} for i, c in enumerate(chips)]
    out = []
    for chip in _read_block(page).get("chips", []):
        label = chip["text"]
        if re.search(r"bundle|beli|buy|\+", label, re.I):
            out.append({"label": label, "selectable": True, "price_final": None, "price_list": None})
            continue
        selected = select_chip(page, label)
        data = extract(page) if selected else {}
        out.append({"label": label, "selectable": bool(selected and norm_chip(data.get("chip_label")) == norm_chip(label)),
                    "price_final": data.get("price_final") if selected else None,
                    "price_list": data.get("price_list") if selected else None})
    return out


def _out_of_stock(block, ld):
    if ld.get("out_of_stock"):
        return True
    scope = " ".join([block.get("buy_text") or "", block.get("pre_text") or ""]).lower()
    return any(t in scope for t in OUT_OF_STOCK_TEXT)


def extract(page):
    """Read the PDP as it currently stands - including whichever chip is selected.

    collect_pinned calls select_chip() first when the pinned row names a chip; here the page
    is only waited on until the price block stops changing, then prices, name, subtitle and
    chip state are read in a single page.evaluate so they all describe the same render.
    """
    _wait_for_product(page)
    _wait_block_stable(page)
    block = _read_block(page)
    ld = _jsonld_offer(page.content())

    sel_price = parse_price(block.get("price_final_raw"))
    txt_price = _first_rp(block.get("pre_text"))
    price_final = sel_price if sel_price is not None else txt_price
    if price_final is None:                      # last resort if the testids ever change
        price_final = _first_rp(_text(page, SELECTORS["page"]))

    low, high = ld.get("low"), ld.get("high")
    if low is not None and (ld.get("count") == 1 or low == high):
        price_check = low                        # single offer: a real second source
    elif low is not None and price_final is not None and not (low - 1 <= price_final <= (high or low) + 1):
        price_check = low                        # price is outside the advertised range: flag it
    else:
        price_check = txt_price if sel_price is not None else None

    cap = re.search(r"Maks\s*\d+", (block.get("pre_text") or "") + "\n" + (_text(page, SELECTORS["page"]) or ""))
    return {
        "name": _display_name(block, ld),
        "price_final": price_final,
        "price_list": parse_price(block.get("price_list_raw")),
        "price_check": price_check,
        "out_of_stock": _out_of_stock(block, ld),
        "location_text": _location(page),
        "chip_label": _chip_label(block),
        "pack_size_text": _chip_label(block),    # a chip is the page's own statement of pack size
        "gate_text": f"per-order cap: {cap.group(0)}" if cap else None,   # a cap, not a spend gate
        "gate_min_spend": None,
    }


# ---------------------------------------------------------------- weekly search
_TILE = '[data-testid^="qa_product_"]'
_TILE_JS = """() => [...document.querySelectorAll('[data-testid^="qa_product_"]')].map(e => {
    const a = e.closest('a') || e.querySelector('a');
    return {t: e.innerText.split('\\n').map(s => s.trim()).filter(Boolean), href: a ? a.href : null}; })"""


def search(page, query, max_tiles=12):
    """Open the site's search for `query` and return up to max_tiles organic tiles (contract: _template.py)."""
    page.goto(SEARCH_URL.format(query=quote_plus(query)), wait_until="domcontentloaded")
    wait_for_results(page, _TILE)
    tiles = []
    for item in page.evaluate(_TILE_JS):
        if "cross_discovery_section" in (item["href"] or ""):      # the "tomorrow" rail is not organic
            continue
        lines = item["t"]
        prices = [l for l in lines if re.fullmatch(r"Rp\s?[\d.]+", l)]
        skip = r"Rp|Diskon|\d+%|Pilihan|Best Deal|Sisa|Maks|Bundle|Harga Terbaik|Clearance"
        name = next((l for l in lines if not re.match(skip, l)
                     and not re.fullmatch(r"[\d.,]+ ?(g|gr|gram|kg|pcs|ml|l)\b.*", l, re.I)), "")
        after = lines[lines.index(name) + 1:] if name in lines else []
        tiles.append({"rank": len(tiles) + 1, "sponsored": "N", "name": name, "pack_options": after[0] if after else "",
                      "price": parse_price(prices[-1]) if prices else None,
                      "price_list": parse_price(prices[0]) if len(prices) > 1 else None,
                      "promo_text": " ".join(l for l in lines if re.match(r"Diskon|\d+%", l)),
                      "url": strip_query(item["href"]), "raw": " | ".join(lines)})
        if len(tiles) >= max_tiles:
            break
    return tiles
