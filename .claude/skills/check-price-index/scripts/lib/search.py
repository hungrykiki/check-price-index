"""Helpers shared by the sites' search() functions (scripts/sites/<site>.py) and the weekly capture."""
import re


def strip_query(url):
    """A product URL without its query string or fragment, as it is pinned."""
    return re.sub(r"[?#].*$", "", url) if url else url


def wait_for_results(page, selector, timeout_ms=15000, gap_ms=500):
    """Wait for the first result tile, then until the tile count stops growing (two equal reads in a row).

    Raises if no tile appears within timeout_ms; the weekly capture reports that as a layout failure."""
    page.wait_for_selector(selector, timeout=timeout_ms, state="attached")
    last = -1
    for _ in range(10):
        count = page.locator(selector).count()
        if count == last:
            return
        last = count
        page.wait_for_timeout(gap_ms)


def search_problem(tiles):
    """(error, failure type) for tiles that are not usable search results, or (None, None) when they are.

    A page that loads but yields no tiles, or tiles without names and prices, means the site's search page
    or tile layout changed: type "layout", which the site-extractor agent can repair."""
    if not tiles:
        return "no tiles found", "layout"
    if not any(t.get("name") and t.get("price") for t in tiles):
        return "tiles have no names or prices (not a results page?)", "layout"
    return None, None


def classify_exception(error):
    """Failure type for an exception raised by a site's search(): "layout" when the page loaded but the
    result tiles never appeared, "failed" for anything else (network, browser, timeouts while loading)."""
    message = str(error)
    if "wait_for_selector" in message or "waiting for locator" in message:
        return "layout"
    return "failed"
