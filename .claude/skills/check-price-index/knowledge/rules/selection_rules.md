# Choosing the comparable items (weekly)

Goal: for each keyword, choose on every site, including Sayurbox, the item shoppers most likely use to judge whether a site is cheap: mainstream, price-sensitive and comparable across sites. The user confirms every pick, so make each one easy to check.

## 1. Write the spec first
Write one line per keyword before looking closely at any single site, using all sites' results together and the hint in `knowledge/config/kvi_list.md`:
- **Variant:** the mainstream one (conventional or lokal, not organic or imported premium), unless the keyword names a variant.
- **Cut or form:** the most common one (whole or pre-cut, fresh or frozen).
- **Pack-size band:** the most common sizes across sites.

Example: "Cabai merah keriting, fresh, 100 to 250 g." Writing the spec first stops one site's assortment from setting the bar.

## 2. Choose on each site
**Hard requirement:** the item fits the spec's variant, cut and pack-size band. Among the items that fit, prefer, in order:
1. A higher organic rank (top 5 over the rest). Sold counts and "terlaris" badges are not captured by the scripts; use them only if you saw them yourself, and say so in the reason.
2. In stock. Never choose an out-of-stock item as the primary unless it is the only fit.
3. Not sponsored.
4. Brand-neutral or house brand over a niche premium brand, unless every site sells the same brand.

Roles:
- **primary:** the best regular item that fits. It must be the same variant on every site (keriting against keriting, never keriting against besar).
- **backup:** up to 2, read only when the primary cannot be. Mainstream backups first. A premium item (organic, premium line, niche brand) may only be the last backup, with `confidence = low`.
- **economy:** see section 3.

## 3. Economy items
Economy-grade items ("Ekonomis", "Value", "Hemat") are in spec: a shopper sees their price, so they count in the index on both sides even though their quality is lower. The index compares Sayurbox's cheapest item (regular or economy) with the cheapest competitor item (regular or economy); `compute_index.py --exclude-economy` gives the regular-only view.
- If a site sells an economy item that fits the spec's cut and pack-size band and can be selected, add it with role `economy`. It is read on every run; it is not a backup.
- Economy items come in two shapes: a separate product ("Boneless Dada Ayam Ekonomis Sayurbox Value"), or, on Sayurbox, a chip of a regular product ("150 g (Ekonomis)" on Cabai Merah Keriting: same URL, different `chip_label`). `weekly_capture.py chips <url>` shows every chip and whether it can be selected (add `--prices` to read each option's price, about 1 s per option); a grey chip cannot and is not pinned. The weekly run lists them in `candidates.md`, with a price for the option the page shows by default.
- A regular item is always the primary. An economy item is the primary only when no regular item fits on that site; flag it.
- If a site has no economy item for the keyword, choose none.

## 4. Gaps
- **No item of the spec's variant on a site:** leave that site blank for the keyword and say so. Never substitute a different variant; it gives an index that looks right and is wrong.
- **Only a different pack-size band fits:** you may choose it with `confidence = low`; the report flags it.
- **Family or bulk packs** (1 kg against 250 g packs) are a different pack-size band, even when labelled Ekonomis: never an economy item or a primary. Astro's "Ikan Dori Ekonomis" 1 kg was pinned as an economy item on 2026-10-09 and made ikan look 58% above the market.
- **A different unit class** (per piece against per gram): do not compare. Flag the keyword as non-comparable.
- **Sold only in a bundle** (Segari's Greenfields UHT only comes with bread or fresh milk): treat it as out of stock on that site, not as an item the site does not sell. Never pin the bundle.
- **Nothing fits in the plain keyword search:** run one extra search (`workflows/weekly.md`, step 1) before calling it a gap.

## 5. Output: `$RUN/2_select/selections.csv`
Columns: `company,keyword,role,product_url,chip_label,spec,selection_reason,confidence`
- The read step uses the first five columns. The last three are for you and the user; the script ignores them.
- `chip_label`: only when the page has chips and a specific one is wanted, copied exactly as `chips` prints it.
- `selection_reason`: one factual line, for example "rank 3; keriting; 150 g chip fits 100 to 250 g".
- `confidence`: `high` = fits variant, cut and band; `medium` = fits, but the tile did not show one attribute (usually the pack size) and the product page must confirm it; `low` = a premium backup, or a different pack-size band.

## 6. Worked examples (from the 2026-10-05 weekly run)
**ayam.** Spec: "Dada ayam boneless, frozen, about 500 g, not marinated."
- The plain "ayam" search is led by whole chickens on Sayurbox (Ayam Utuh 850 g, ranks 1 to 4) and by whole and cut broilers on Segari. None of them fits the spec, however high they rank.
- Sayurbox's plain search does show Sreeya Fillet Dada Ayam 500 g (rank 5), but its own house-brand breast appears only in the extra search `dada ayam boneless`. Choose Sayurbox Boneless Dada Ayam, chip "500 g", as primary; Boneless Dada Ayam Ekonomis Sayurbox Value 500 gram as economy; Sreeya Fillet Dada Ayam as backup.
- In Segari's extra search, Dada Ayam Boneless Fresh (rank 8) ranks above Dada Ayam Boneless Frozen (rank 9). The spec says frozen, so Frozen is the primary and Fresh the backup. Fitting the spec beats rank.
- Wrong: the top "ayam" result, or Sreeya Ayam Nanas (a marinated product) as a breast.

**cabe merah.** Spec: "Cabai merah keriting, fresh, 100 to 250 g."
- Sayurbox shows Cabai Rawit Merah (rank 1, a different variant), Cabai Merah Keriting Organik 150 g (rank 2, premium), Cabai Merah Keriting (rank 3) and Cabai Merah Besar (rank 4, a different variant).
- Choose rank 3. Its chips are "50 gram", "150 g (Ekonomis)" and "150 g": "150 g" is the primary (50 g is outside the band) and "150 g (Ekonomis)" the economy item, on the same URL. The organic item may only be the last backup, at low confidence. Rawit and besar are never chosen, even though they rank higher.
- On Segari, Cabai Merah Besar 150 gram ranks first, but Cabai Merah Keriting 100 gram (rank 2) is the primary and Cabai Merah Keriting Ekonomis 100 gram the economy item.

**beras on Sayurbox (a gap).** Spec: "Beras putih, regular grade, 5 kg." Both "beras" and "beras putih 5 kg" show only a 2 kg premium-brand pack (Hotel Beras Putih Slyp Super) and organic or specialty rice. Leave Sayurbox blank for beras and say so; a premium 2 kg pack fails the variant, not just the size band.
