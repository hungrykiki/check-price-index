"""Parsing and matching helpers shared by the pipeline and the site extractors.

Sections: prices, units and pack sizes, product names, JSON-LD, chips.
"""
import difflib
import json
import re

# ---------------------------------------------------------------- prices
def parse_price(value):
    """'Rp12.500' -> 12500, 12500.0 -> 12500, '12500.00' -> 12500, None -> None."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return int(value) if float(value).is_integer() else float(value)
    text = re.sub(r"(?i)rp|idr", "", str(value)).strip()
    m = re.search(r"\d[\d.,]*", text)
    if not m:
        return None
    s = m.group(0).rstrip(".,")
    if "." in s and "," in s:
        s = s.replace(".", "").replace(",", ".")
    elif "." in s:
        if re.fullmatch(r"\d{1,3}(\.\d{3})+", s):
            s = s.replace(".", "")
    elif "," in s:
        s = s.replace(",", "") if re.fullmatch(r"\d{1,3}(,\d{3})+", s) else s.replace(",", ".")
    try:
        num = float(s)
    except ValueError:
        return None
    return int(num) if num.is_integer() else num


# ---------------------------------------------------------------- units and pack sizes
# One table for every script. Spellings are folded to a canonical unit first, so "butir" and
# "pcs" (or "gram" and "g") are the same unit everywhere.
UNIT_ALIASES = {"gr": "g", "gram": "g", "gm": "g", "kilo": "kg", "liter": "l", "lt": "l",
                "pc": "pcs", "butir": "pcs", "biji": "pcs", "buah": "pcs", "bh": "pcs", "pak": "pack"}
WEIGHT_G = {"g": 1.0, "kg": 1000.0, "ons": 100.0}
VOLUME_ML = {"ml": 1.0, "l": 1000.0}
COUNT_UNITS = {"pcs", "pack", "ikat", "sisir", "bungkus", "ekor", "tray", "papan", "isi", "kotak",
               "box", "paket", "set", "dus"}

_SIZE_UNITS = "kg|kilo|gram|gr|gm|g|ml|liter|lt|l|pcs|pc|butir|biji|buah|pack|pak|ikat|sisir|bungkus"
SIZE_RE = re.compile(rf"(?:(\d+)\s*[x×]\s*)?(\d+(?:[.,]\d+)?)\s*({_SIZE_UNITS})\b", re.I)
RANGE_RE = re.compile(rf"(\d+(?:[.,]\d+)?)\s*[-–]\s*(\d+(?:[.,]\d+)?)\s*({_SIZE_UNITS})\b", re.I)
_NETT_RE = re.compile(r"\bnet+o?\b[^|,;/()]*", re.I)


def canonical_unit(unit):
    unit = (unit or "").strip().lower()
    return UNIT_ALIASES.get(unit, unit)


def unit_class(unit):
    """'weight', 'volume', 'count:<unit>' (counts of different units are not comparable) or None."""
    unit = canonical_unit(unit)
    if unit in WEIGHT_G:
        return "weight"
    if unit in VOLUME_ML:
        return "volume"
    return f"count:{unit}" if unit in COUNT_UNITS else None


def to_base(value, unit):
    """(amount in g / ml / count, class) so sizes compare across g/kg, ml/l, and counts; else None."""
    unit = canonical_unit(unit)
    if unit in WEIGHT_G:
        return value * WEIGHT_G[unit], "weight"
    if unit in VOLUME_ML:
        return value * VOLUME_ML[unit], "volume"
    return (value, "count") if unit in COUNT_UNITS else None


def unit_price(price, qty, unit, weight_basis=100, volume_basis=100):
    """Normalize a price to a comparable unit.

    Returns (unit_price, label, class), for example (8100.0, "per 100 g", "weight"), or None when
    the price, quantity or unit is unusable.
    """
    cls, unit = unit_class(unit), canonical_unit(unit)
    if price is None or not qty or cls is None:
        return None
    if cls == "weight":
        return price / (qty * WEIGHT_G[unit]) * weight_basis, f"per {weight_basis:g} g", cls
    if cls == "volume":
        return price / (qty * VOLUME_ML[unit]) * volume_basis, f"per {volume_basis:g} ml", cls
    return price / qty, f"per {unit}", cls


def size_class(unit):
    """'weight', 'volume' or 'count' for a size unit (counts of any kind together), else None."""
    base = to_base(1, unit)
    return base[1] if base else None


def _pick(matches, prefer):
    """The first match whose unit is of the class `prefer`, else the first match."""
    return next((m for m in matches if prefer and size_class(m.group(m.lastindex)) == prefer), matches[0] if matches else None)


def parse_size(text, prefer=None):
    """Return (total_value, unit) from text like '2 x 250 g' or '10 Butir', else None.
    prefer ('weight', 'volume' or 'count'): when the text states several sizes ('Isi 9 Pcs 450 gram'),
    the first one of that class wins."""
    m = _pick(list(SIZE_RE.finditer(text or "")), prefer)
    if not m:
        return None
    multiplier = int(m.group(1)) if m.group(1) else 1
    return float(m.group(2).replace(",", ".")) * multiplier, m.group(3).lower()


def parse_size_range(text, prefer=None):
    """Return (low, high, unit) from '450 - 500 gram / pack' or '1 kg / pack' (low == high).

    "Nett ..." fragments are dropped first: on frozen items the nett weight is the weight after
    defrosting, while the communicated pack size is the frozen weight. prefer: as in parse_size.
    """
    text = _NETT_RE.sub(" ", text or "")
    m = _pick(list(RANGE_RE.finditer(text)), prefer)
    single = parse_size(text, prefer)
    if m and not (prefer and single and size_class(m.group(3)) != prefer and size_class(single[1]) == prefer):
        low, high = (float(m.group(i).replace(",", ".")) for i in (1, 2))
        return min(low, high), max(low, high), m.group(3).lower()
    return (single[0], single[0], single[1]) if single else None


def sizes_match(v1, u1, v2, u2, tol=0.01):
    a, b = to_base(v1, u1), to_base(v2, u2)
    if not a or not b or a[1] != b[1]:
        return False
    return abs(a[0] - b[0]) <= tol * max(a[0], b[0])


def size_in_range(pin_value, pin_unit, low, high, unit, tol=0.01):
    """True if the pinned size lies inside [low, high] (same unit class, tolerance tol)."""
    pin, lo, hi = to_base(pin_value, pin_unit), to_base(low, unit), to_base(high, unit)
    if not (pin and lo and hi) or not (pin[1] == lo[1] == hi[1]):
        return False
    return lo[0] * (1 - tol) <= pin[0] <= hi[0] * (1 + tol)


# ---------------------------------------------------------------- product names
def _tokens(s):
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).split()


def name_score(pinned, page):
    """0..1 similarity: max of token containment and sequence ratio."""
    p, q = _tokens(pinned), _tokens(page)
    if not p or not q:
        return 0.0
    contain = sum(1 for t in p if t in q) / len(p)
    ratio = difflib.SequenceMatcher(None, " ".join(p), " ".join(q)).ratio()
    return max(contain, ratio)


# ---------------------------------------------------------------- JSON-LD
def _walk(node):
    if isinstance(node, dict):
        yield node
        for v in node.values():
            yield from _walk(v)
    elif isinstance(node, list):
        for v in node:
            yield from _walk(v)


def jsonld_product(html):
    """Return {'name','price','out_of_stock'} from the first schema.org Product, else {}."""
    for m in re.finditer(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', html or "", re.S | re.I):
        try:
            data = json.loads(m.group(1).strip())
        except (ValueError, TypeError):
            continue
        for node in _walk(data):
            t = node.get("@type")
            if "Product" not in (t if isinstance(t, list) else [t]):
                continue
            offers = node.get("offers")
            offers = (offers[0] if offers else {}) if isinstance(offers, list) else (offers or {})
            availability = str(offers.get("availability", "")).lower()
            return {"name": node.get("name"),
                    "price": parse_price(offers.get("price", offers.get("lowPrice"))),
                    "out_of_stock": "outofstock" in availability or "soldout" in availability}
    return {}


# ---------------------------------------------------------------- chips
def norm_chip(label):
    """Normalise a chip label for exact comparison: '175 gr' and '175gr' match, 'Coklat' != 'Vanila'."""
    return re.sub(r"[^a-z0-9]+", "", (label or "").lower())
