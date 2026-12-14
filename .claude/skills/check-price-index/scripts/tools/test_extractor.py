#!/usr/bin/env python3
"""Try one site's extractor on one product URL and print what it returns.

Usage: python3 scripts/tools/test_extractor.py <Company> <product_url>
Needs Chrome running with remote debugging (see docs/OPERATING.md). Used by the site-extractor agent while
building or repairing an extractor, and handy for debugging by hand.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib.browser import chrome, new_page
from lib.extractors import load_extractor
from lib.schema import DEFAULT_CDP

if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    company, url = sys.argv[1:]
    ext = load_extractor(company)
    if ext is None:
        sys.exit(f"No extractor for {company} yet (scripts/sites/<name>.py).")
    with chrome(DEFAULT_CDP) as browser:
        page = new_page(browser)
        page.goto(url, wait_until="domcontentloaded", timeout=30000)
        page.wait_for_timeout(1500)
        print(json.dumps(ext.extract(page), indent=2, ensure_ascii=False, default=str))
        page.close()
