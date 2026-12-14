# Extraction schema

One row per product in `$RUN/extracted_prices.csv`: a search tile (weekly capture keeps the top 12 organic results) or a product page read. The scripts write these rows; fill them by hand only in a manual capture (`workflows/fallback.md`). Columns, in this order:

| Column | Meaning | Rules |
|---|---|---|
| run_date | YYYY-MM-DD | Date of capture |
| company | Site name | As in competitors.md |
| keyword | Search term used | Verbatim |
| rank | Position among organic results, 1 to 12 | Sponsored tiles get blank rank |
| sponsored | Y or N | Y if labelled ad / sponsored / promoted |
| sku_name | Product name exactly as displayed | Keep brand and size text |
| variant | Core product type | E.g. for "bawang merah": lokal, brebes, import. For "ayam": whole, breast, thigh |
| subvariant | Attribute that changes the value proposition, if any | E.g. economy, organic, hydroponic, free range, premium, grade A, pre-cut, frozen. Blank if standard. `economy` marks an economy-grade item, which counts in the price index (see selection_rules.md) |
| chip_label | Text of the selected chip (a selectable option such as a size or flavor) on the product page | Blank if the product has no chips. Copied into `tracked_skus.csv` when the item is pinned |
| pack_size_raw | Size text as displayed | E.g. "2 x 250 g", "500gr", "1 ikat", "isi 10". In scripted daily rows it is the page's own text (for example "450 - 500 gram / pack"); `pack_size_value` and `pack_size_unit` come from the pin, which must lie inside that size |
| pack_size_value | Total quantity as a number | Multiply multipacks: "2 x 250 g" is 500 |
| pack_size_unit | g, kg, ml, l, pcs, pack, ikat, butir, sisir, etc. | Lowercase |
| price_list | Original price before discount | Number, no currency symbol or separators. Blank if no discount shown |
| price_final | Price the shopper pays | Number in IDR, no separators |
| promo_flag | Y or N | Y if discounted, tebus murah or flash sale |
| promo_type | Name of promotion | Buy X Get Y, Discount, Tebus Murah, Flash sale, etc |
| gate_condition | Condition attached to the promo | Free text, e.g. "min spend Rp119.000; max 1x per user per day" or "per-order cap: Maks 5". Blank if none |
| gate_min_spend | Minimum basket in IDR | Number. Set only when the promo price needs a minimum basket. Blank otherwise |
| gated_price | Promo price that needs `gate_min_spend` | Number. When set, `price_final` holds the everyday price (the list price) and this holds what the shopper pays with the basket. Blank if no spend gate |
| in_stock | Y or N | N if sold out or unavailable |
| popularity_signal | Sold count, rating count, "terlaris" badge, if shown | Free text. Not captured by the scripts; fill it only in a manual capture |
| capture_ref | Product page URL | Absolute URL of the product page, query string removed (from the tile link). Required for every row. Not a tile position (put that in `rank`). Copied into `tracked_skus.csv` as `product_url` when the item is pinned |
| selected | Y or blank | Set in the selection step |
| selection_reason | One line | Set in the selection step |
| confidence | high, medium, low | Match quality for selected rows; also use low for hard-to-read tiles |
| notes | Anything odd | Price ranges, unreadable text, weight estimated by seller, etc. |

Roles in `knowledge/config/tracked_skus.csv`: `primary` (the regular item compared), `backup` (used only if the primary cannot be read), `economy` (an economy-grade item, always collected, competes in the index; its rows carry `subvariant = economy`).

Gated promos
- A spend gate (a price that needs a minimum basket) is kept, not dropped. `price_final` stays the everyday price, `gated_price` is the displayed promo price, and `compute_index.py` reports both indexes (`price_index`, everyday vs everyday, and `price_index_with_gates`, which the report and dashboard lead with).
- Per-order or per-user caps without a minimum spend (for example "Maks 5") go in `gate_condition` only. `gated_price` stays blank.
- Scripted sites read this from the product page (Segari: the "Lihat S&K" dialog). For browser-collected sites, read the terms link or the search tile ("Min. belanja ...") and fill the same columns by hand.

Parsing conventions
- Prices in Indonesia use "." as thousands separator: "Rp12.500" is 12500.
- "gr", "gram", "gm" mean g. "kg" and "kilo" mean kg. "pak", "bungkus" mean pack.
- Manual capture: if the pack size is not on the tile, open the product page only if the item is a candidate for selection. Otherwise leave it blank and note it.
- If a tile shows several pack sizes, record the displayed price and note it. The size that fits the spec is chosen in the selection step (on Sayurbox with `weekly_capture.py chips`).
- Frozen items: the pack size is the frozen weight in the name or chip. A "Nett" weight is the weight after defrosting and is never the pack size.
- Keep the size text as displayed in `pack_size_raw` next to the normalized `pack_size_value` and `pack_size_unit`, so a reviewer can check the conversion.
