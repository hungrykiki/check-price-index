"""Loading site extractors (scripts/sites/<site>.py) and reading a site's delivery location."""
import importlib.util
from pathlib import Path

SITES_DIR = Path(__file__).resolve().parents[1] / "sites"


def slug(company):
    return "".join(ch for ch in company.lower() if ch.isalnum())


def load_extractor(company):
    """Load scripts/sites/<slug>.py, or return None if it has not been built yet."""
    path = SITES_DIR / f"{slug(company)}.py"
    if not path.exists():
        return None
    spec = importlib.util.spec_from_file_location(f"site_{slug(company)}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def read_site_location(page, ext):
    """Read the delivery location once per site on a page that shows it (product pages often do not).

    Returns {"text"}, "" when it could not be read; lib/location.py judges it. Never changes the address.
    """
    url = getattr(ext, "LOCATION_URL", None)
    if not url or not hasattr(ext, "read_location"):
        return {"text": ""}
    text = ""
    for _ in range(2):                           # a slow header often renders after one reload
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=30000)
            for _ in range(8):                   # the header renders after load
                page.wait_for_timeout(1000)
                text = (ext.read_location(page) or "").strip()
                if text:
                    break
        except Exception:
            pass
        if text:
            break
    return {"text": text}
