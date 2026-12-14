#!/usr/bin/env python3
"""Try one site's weekly search (search() in scripts/sites/<site>.py) and print what it returns.

  test_search.py <Company> --query "cabe merah"     one search: the tiles, and whether they are usable
  test_search.py <Company> --known-answer           each pinned URL must come back from a search for its
                                                    exact name or, failing that, its keyword (Astro ranks
                                                    exact names loosely). Exit 0 = pass, 1 = fail.

The known-answer check is the acceptance test for a search repair (site-extractor agent, REPAIR-SEARCH
mode). The orchestrator runs it again after the agent reports success, so the agent never has the last word
on its own repair. Needs Chrome running with remote debugging (docs/OPERATING.md, Setup).
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib.browser import chrome, new_page
from lib.extractors import load_extractor
from lib.schema import DEFAULT_CDP, TRACKED_SKUS, read_csv
from lib.search import search_problem

MIN_SHARE = 0.8         # share of pinned items whose URL must come back; a few pins come from extra searches


def known_answer_result(found, min_share=MIN_SHARE):
    """found: [(sku_name, url, came_back: bool, usable: bool)]. Passes when every search gave usable tiles
    and at least min_share of the pinned URLs came back."""
    if not found:
        return False, "no pinned items for this site"
    hits = sum(1 for *_, came_back, _ in found if came_back)
    usable = all(u for *_, u in found)
    share = hits / len(found)
    ok = usable and share >= min_share
    why = f"{hits}/{len(found)} pinned URLs found ({share:.0%}, need {min_share:.0%})"
    return ok, why + ("" if usable else "; some searches gave no usable tiles")


def pinned_items(company):
    """One (keyword, sku_name, url) per pinned product URL of the company (chips share a URL)."""
    seen, out = set(), []
    for r in read_csv(TRACKED_SKUS):
        if r["company"] == company and r.get("product_url") and r["product_url"] not in seen:
            seen.add(r["product_url"])
            out.append((r["keyword"], r["sku_name"], r["product_url"]))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("company")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--query")
    mode.add_argument("--known-answer", action="store_true")
    ap.add_argument("--min-share", type=float, default=MIN_SHARE)
    args = ap.parse_args()

    ext = load_extractor(args.company)
    if ext is None or not hasattr(ext, "search"):
        sys.exit(f"{args.company} has no search() in scripts/sites/ yet.")
    with chrome(DEFAULT_CDP) as browser:
        page = new_page(browser)
        if args.query:
            tiles = ext.search(page, args.query)
            for t in tiles:
                print(f"{t['rank']:>2} {str(t.get('name'))[:44]:44} {str(t.get('pack_options'))[:20]:20} {t.get('price')}  {t.get('url')}")
            error, kind = search_problem(tiles)
            print(f"\n{len(tiles)} tiles; " + (f"NOT USABLE ({kind}): {error}" if error else "usable"))
            page.close()
            sys.exit(1 if error else 0)

        found, cache = [], {}

        def run(query):
            if query not in cache:
                try:
                    cache[query] = ext.search(page, query)
                except Exception as e:
                    cache[query] = []
                    print(f"  error searching '{query}': {type(e).__name__}: {str(e)[:80]}")
            return cache[query]

        for keyword, name, url in pinned_items(args.company):
            tiles, via = run(name), "name"
            if url not in [t.get("url") for t in tiles]:
                tiles, via = run(keyword), "keyword"
            came_back = url in [t.get("url") for t in tiles]
            usable = search_problem(tiles)[0] is None
            found.append((name, url, came_back, usable))
            print(f"  {('found (' + via + ')') if came_back else 'MISSING':15} {name[:50]:50} {'' if usable else '(no usable tiles)'}")
        page.close()
    ok, why = known_answer_result(found, args.min_share)
    print(f"\nKNOWN-ANSWER {args.company}: {'PASS' if ok else 'FAIL'} - {why}")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
