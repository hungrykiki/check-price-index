# Competitors

The companies the tool compares. Every script reads this table (through `scripts/lib/config.py`), so a site is added or removed here and nowhere else.

- **Company**: the name used in the pins, the run files, the report and the dashboard.
- **Product URL prefix**: how every product page link on the site starts. A weekly pick whose link does not contain it (without `https://`) is rejected.
- **Own company**: `yes` on exactly one row: the company whose prices are indexed against the others.

A new company also needs its code in `scripts/sites/<company>.py` (the name in lowercase, letters and digits only). Until it exists, runs report the site as `build`; the code is never built automatically, only when you ask.

| Company | Product URL prefix | Own company |
|---|---|---|
| Sayurbox | https://www.sayurbox.com/product/ | yes |
| Segari | https://segari.id/p/ | |
| Astro | https://www.astronauts.id/p/ | |
