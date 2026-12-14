"""Attaching to the user's Chrome. It must be running with remote debugging; see docs/OPERATING.md."""
import sys
from contextlib import contextmanager

VIEWPORT = {"width": 1280, "height": 900}


@contextmanager
def chrome(cdp_url):
    """Yield a Playwright browser attached to the user's Chrome, or exit with a clear message."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        sys.exit("Playwright is not installed. Run: pip install playwright")
    with sync_playwright() as p:
        try:
            browser = p.chromium.connect_over_cdp(cdp_url)
        except Exception as e:
            sys.exit(f"Cannot reach Chrome at {cdp_url}. Start it with remote debugging first. ({e})")
        yield browser


def new_page(browser, viewport=VIEWPORT):
    page = browser.contexts[0].new_page()
    page.set_viewport_size(viewport)
    return page
