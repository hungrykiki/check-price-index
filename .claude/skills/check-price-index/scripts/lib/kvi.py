"""Reading knowledge/config/kvi_list.md, by column header, for every script that needs the KVI list.

Columns: KVI | Department | CDT group | Search term | Unit | Comparable spec. The older layout
(Keyword | Category | Preferred unit | Comparable spec hint) is still read: there the keyword is also the search
term and the category is also the group.
"""
import re
from collections import OrderedDict
from functools import lru_cache
from pathlib import Path

from lib.schema import KVI_LIST

ALIASES = {
    "id": ("kvi", "keyword"),
    "department": ("department", "category"),
    "group": ("cdt group", "group"),
    "search": ("search term", "search"),
    "unit": ("unit", "preferred unit"),
    "spec": ("comparable spec", "comparable spec hint (optional)", "comparable spec hint", "spec"),
}


def _cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def read_kvi_list(path=KVI_LIST):
    """OrderedDict {kvi id: {department, group, search, unit, spec}} in table order."""
    lines = [l for l in Path(path).read_text(encoding="utf-8").splitlines() if l.strip().startswith("|")]
    if not lines:
        return OrderedDict()
    header = [h.lower() for h in _cells(lines[0])]
    where = {field: next((header.index(n) for n in names if n in header), None) for field, names in ALIASES.items()}
    if where["id"] is None:
        raise ValueError(f"{path}: the KVI table needs a 'KVI' (or 'Keyword') column")
    out = OrderedDict()
    for line in lines[1:]:
        cells = _cells(line)
        if not cells or set(cells[0]) <= set("-: "):
            continue                                            # the |---| separator row
        get = lambda f: cells[where[f]] if where[f] is not None and where[f] < len(cells) else ""
        kvi = get("id")
        if not kvi:
            continue
        out[kvi] = {"department": get("department"), "group": get("group") or get("department"),
                    "search": get("search") or kvi, "unit": get("unit"), "spec": get("spec")}
    return out


def renamed_kvis(path=KVI_LIST):
    """{old id: new id} from the "Renamed KVIs" list ("- ayam → dada ayam")."""
    text = Path(path).read_text(encoding="utf-8")
    section = text.split("## Renamed KVIs", 1)[1] if "## Renamed KVIs" in text else ""
    return {m.group(1).strip(): m.group(2).strip()
            for m in re.finditer(r"^\s*[-*]\s*(.+?)\s*(?:→|->)\s*(.+?)\s*$", section, re.M)}


@lru_cache(maxsize=None)
def _renames():
    return renamed_kvis()


def current_id(keyword):
    """A keyword as recorded by any run, under today's KVI id."""
    keyword = (keyword or "").strip()
    return _renames().get(keyword, keyword)
