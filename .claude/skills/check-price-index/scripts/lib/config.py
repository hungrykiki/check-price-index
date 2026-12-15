"""The site list and the personal settings, read by every script through this one module.

  knowledge/config/competitors.md       the companies compared: name, product URL prefix, and which one is the own
                                        company (the one indexed against the others). In git.
  knowledge/config/local_settings.json  optional and personal, not in git (start from local_settings.example.json):
                                        an expected delivery-location label per site.
"""
import json
from functools import lru_cache
from pathlib import Path

from lib.schema import CONFIG_DIR

COMPETITORS = CONFIG_DIR / "competitors.md"
LOCAL_SETTINGS = CONFIG_DIR / "local_settings.json"
LOCAL_SETTINGS_EXAMPLE = CONFIG_DIR / "local_settings.example.json"
COLUMNS = ("company", "product url prefix", "own company")


class ConfigError(ValueError):
    """A config file that cannot be used; the message says how to fix it."""


def _cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def read_competitors(path=COMPETITORS):
    """[{company, url_prefix, own}] in table order. Exactly one row is the own company."""
    path = Path(path)
    lines = [l for l in path.read_text(encoding="utf-8").splitlines() if l.strip().startswith("|")]
    header = [h.lower() for h in _cells(lines[0])] if lines else []
    if not all(c in header for c in COLUMNS):
        raise ConfigError(f"{path}: needs a table with the columns Company | Product URL prefix | Own company")
    where = {c: header.index(c) for c in COLUMNS}
    rows = []
    for line in lines[1:]:
        cells = _cells(line)
        if not cells or set(cells[0]) <= set("-: "):
            continue                                            # the |---| separator row
        get = lambda c: cells[where[c]] if where[c] < len(cells) else ""
        if get("company"):
            rows.append({"company": get("company"), "url_prefix": get("product url prefix"),
                         "own": get("own company").lower() in ("yes", "y", "x", "true")})
    names = [r["company"].lower() for r in rows]
    if len(set(names)) != len(names):
        raise ConfigError(f"{path}: a company is listed twice")
    own = [r["company"] for r in rows if r["own"]]
    if len(own) != 1:
        raise ConfigError(f"{path}: mark exactly one company as the own company with 'yes' (found {len(own)})")
    return rows


@lru_cache(maxsize=None)
def _competitors():
    return tuple(read_competitors())


def sites():
    """Every company compared, own company included, in table order."""
    return [r["company"] for r in _competitors()]


def own_company():
    return next(r["company"] for r in _competitors() if r["own"])


def url_prefixes():
    """{company: the start of its product page links, without the scheme} for the sites that give one."""
    return {r["company"]: r["url_prefix"].split("://", 1)[-1] for r in _competitors() if r["url_prefix"]}


def read_local_settings(path=LOCAL_SETTINGS):
    """The personal settings, or {} when the file does not exist: every setting in it is optional."""
    path = Path(path)
    if not path.exists():
        return {}
    fix = f"Fix it, or delete it and copy {LOCAL_SETTINGS_EXAMPLE.name} to {path.name} to start again."
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise ConfigError(f"{path} is not valid JSON ({e.msg}, line {e.lineno}). {fix}") from None
    labels = data.get("expected_location", {}) if isinstance(data, dict) else None
    if not isinstance(labels, dict) or not all(isinstance(v, str) for v in labels.values()):
        raise ConfigError(f'{path}: "expected_location" must map each company to a text label (or ""). {fix}')
    return data


def expected_locations(path=LOCAL_SETTINGS):
    """{company, lowercase: expected label, lowercase} for the sites that have one; an empty label means none."""
    labels = read_local_settings(path).get("expected_location", {})
    return {c.strip().lower(): v.strip().lower() for c, v in labels.items() if v.strip()}
