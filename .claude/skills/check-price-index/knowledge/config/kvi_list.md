# KVI Item List

One row per key value item (KVI). The scripts read the columns by their header names:

- **KVI**: the item's id. Pins, the price history and the dashboard all key on it. To rename one, change it here, change it in `tracked_skus.csv`, and add a line under "Renamed KVIs" so older runs follow.
- **Row order** ranks the KVIs by how much they weigh in a customer's basket and price perception, most important first. The dashboard and the report list departments, groups and KVIs in this order; move a row to change it.
- **Department** and **CDT group**: how the dashboard groups KVIs. The groups are a merchandising stand-in for a Customer Decision Tree and can be replaced by a real one.
- **Search term**: what the weekly capture types into each site's search. Use the wording a shopper would use (Bahasa Indonesia is usually best).
- **Unit**: the basis for unit prices: per 100 g for weight, per 100 ml for volume, per butir or per pcs for counts.
- **Comparable spec**: what counts as the same item on every site. A size band in it ("100 to 250 g") is checked by the scripts. Where a variety is preferred, the spec names the acceptable fallbacks (chosen at low confidence) and what never counts.

| KVI | Department | CDT group | Search term | Unit | Comparable spec |
|---|---|---|---|---|---|
| beras | Staples | Beras | beras | per 100 g | beras putih, 5 kg pack, regular grade; not organic, not a premium brand, not red rice (merah) |
| santan | Staples | Bumbu dapur | sasa santan | per 100 ml | Sasa Santan cair, 65 ml; not powder (bubuk) |
| telur | Protein | Telur | telur ayam | per butir | telur ayam negeri (regular), pack of 10 butir, not organic, omega, free range or puyuh |
| dada ayam | Protein | Ayam potong | dada ayam boneless | per 100 g | dada ayam boneless (breast fillet), fresh or frozen, 500 g; not marinated or processed |
| ayam paha atas | Protein | Ayam potong | paha atas ayam | per 100 g | paha atas ayam (thigh), bone-in, fresh or frozen, 500 g; not marinated |
| ayam paha bawah | Protein | Ayam potong | paha bawah ayam | per 100 g | paha bawah ayam (drumstick), fresh or frozen, 500 g; not marinated |
| ayam sayap | Protein | Ayam potong | sayap ayam | per 100 g | sayap ayam (wing), fresh or frozen, 500 g; not marinated |
| tempe | Protein | Olahan kedelai | tempe | per 100 g | tempe papan or bungkus, 200 to 500 g; not chips, not seasoned |
| tahu putih | Protein | Olahan kedelai | tahu putih | per 100 g | plain white tofu, 200 to 500 g; not fried, not seasoned |
| tahu kuning | Protein | Olahan kedelai | tahu kuning | per 100 g | yellow tofu, 200 to 500 g; not fried |
| ikan kembung | Protein | Ikan beku | ikan kembung | per 100 g | ikan kembung, whole, frozen or fresh, 300 to 600 g; not marinated |
| ikan dori | Protein | Ikan beku | ikan dori fillet | per 100 g | ikan dori fillet, frozen, 200 to 500 g; not a family pack |
| cabe rawit | Vegetables | Bumbu | cabai rawit merah | per 100 g | cabai rawit merah, fresh, 100 to 250 g |
| cabe merah | Vegetables | Bumbu | cabai merah keriting | per 100 g | cabai merah keriting, fresh, 100 to 250 g |
| bawang merah | Vegetables | Bumbu | bawang merah | per 100 g | regular, 100 to 200 g |
| bawang putih | Vegetables | Bumbu | bawang putih | per 100 g | regular, 100 to 200 g |
| cabe merah besar | Vegetables | Bumbu | cabai merah besar | per 100 g | cabai merah besar, fresh, 100 to 250 g; not keriting or rawit; not dried or ground |
| kentang | Vegetables | Umbi | kentang | per 100 g | kentang sayur, 500 to 1000 g; not baby potatoes, not frozen fries |
| wortel | Vegetables | Umbi | wortel | per 100 g | wortel lokal, 250 to 1000 g |
| bayam | Vegetables | Sayur daun | bayam | per 100 g | bayam hijau, 200 to 500 g; not baby spinach |
| kangkung | Vegetables | Sayur daun | kangkung | per 100 g | kangkung, 200 to 500 g |
| sawi | Vegetables | Sayur daun | sawi hijau | per 100 g | sawi hijau (caisim), 200 to 500 g; not sawi putih |
| pakchoy | Vegetables | Sayur daun | pakcoy | per 100 g | pakcoy, 200 to 500 g; not baby pakcoy |
| selada | Vegetables | Sayur daun | selada | per 100 g | selada keriting or romaine, 150 to 300 g; not a salad mix |
| tomat | Vegetables | Sayur buah & polong | tomat | per 100 g | tomat merah, 250 to 1000 g; not cherry tomatoes |
| timun | Vegetables | Sayur buah & polong | timun | per 100 g | timun lokal, 250 to 1000 g; not japanese cucumber |
| jagung | Vegetables | Sayur buah & polong | jagung manis | per 100 g | sweet corn, whole cob, 250 to 1000 g; not kernels in a can or cup |
| buncis | Vegetables | Sayur buah & polong | buncis | per 100 g | buncis, 200 to 500 g; not baby buncis |
| brokoli | Vegetables | Sayur buah & polong | brokoli | per 100 g | brokoli, 200 to 500 g |
| jamur enoki | Vegetables | Jamur | jamur enoki | per 100 g | jamur enoki, fresh, 100 to 250 g |
| jamur tiram | Vegetables | Jamur | jamur tiram | per 100 g | jamur tiram, fresh, 150 to 300 g |
| pisang | Fruits | Buah tropis | pisang cavendish | per 100 g | pisang cavendish, 0.5 to 1.5 kg; else another eating banana (ambon, mas, raja) at low confidence; never cooking bananas (kepok, tanduk) |
| jeruk makan | Fruits | Buah tropis | jeruk medan | per 100 g | jeruk medan, 0.5 to 1 kg; else another sweet local orange (pontianak, siam) at low confidence; never imported mandarins or navel oranges |
| mangga | Fruits | Buah tropis | mangga harum manis | per 100 g | mangga harum manis, 0.5 to 1 kg; else another eating mango (gedong gincu, manalagi) at low confidence; never young mango for rujak |
| alpukat | Fruits | Buah tropis | alpukat mentega | per 100 g | alpukat mentega, 0.5 to 1 kg; else another local avocado at low confidence; never imported Hass |
| buah naga | Fruits | Buah tropis | buah naga merah | per 100 g | buah naga merah (red flesh), 0.4 to 1 kg or a weighed piece |
| jeruk nipis | Fruits | Jeruk peras | jeruk nipis | per 100 g | jeruk nipis, 250 to 500 g |
| lemon | Fruits | Jeruk peras | lemon | per 100 g | lemon, local or imported, 250 to 500 g or weighed pieces |
| apel | Fruits | Buah impor | apel fuji | per 100 g | apel fuji (imported), 0.5 to 1 kg; else another everyday imported red apple (royal gala, red delicious) at low confidence; never local apples (malang, manalagi) or premium varieties (envy, honeycrisp) |
| anggur | Fruits | Buah impor | anggur seedless | per 100 g | seedless grapes, red or green, 250 to 500 g; never shine muscat or other premium grapes |
| pir | Fruits | Buah impor | pir madu | per 100 g | pir madu (sweet Asian pear), 0.5 to 1 kg; else another Asian pear (century, ya) at low confidence; never packham or forelle |
| susu | Dairy | Susu UHT | greenfields susu | per 100 ml | Greenfields Full Cream UHT, 1 l; not flavoured, not low fat |

## Renamed KVIs
Older runs recorded these under the old id; the price history, the drift check and the dashboard read them under the new one.

- ayam → dada ayam
- ikan → ikan dori
