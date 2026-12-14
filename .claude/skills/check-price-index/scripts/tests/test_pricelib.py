import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib.pricelib import (canonical_unit, name_score, norm_chip, parse_price, parse_size, parse_size_range,
                          size_in_range, unit_class, unit_price)


class ParsePrice(unittest.TestCase):
    def test_indonesian_thousands_separator(self):
        self.assertEqual(parse_price("Rp12.500"), 12500)
        self.assertEqual(parse_price("Rp 1.234.567"), 1234567)

    def test_numbers_and_empty(self):
        self.assertEqual(parse_price(12500.0), 12500)
        self.assertEqual(parse_price("12500.00"), 12500)
        self.assertIsNone(parse_price(None))
        self.assertIsNone(parse_price("habis"))


class Units(unittest.TestCase):
    def test_spellings_fold_to_one_unit(self):
        self.assertEqual(canonical_unit("Gram"), "g")
        self.assertEqual(canonical_unit("butir"), "pcs")
        self.assertEqual(unit_class("gr"), unit_class("kg"))
        self.assertEqual(unit_class("butir"), unit_class("pcs"))

    def test_different_count_units_are_not_comparable(self):
        self.assertNotEqual(unit_class("pcs"), unit_class("pack"))
        self.assertIsNone(unit_class("bunch"))

    def test_unit_price_per_100g(self):
        self.assertEqual(unit_price(40500, 500, "gram"), (8100.0, "per 100 g", "weight"))
        self.assertAlmostEqual(unit_price(84500, 5, "kg")[0], 1690.0)

    def test_unit_price_per_piece_and_invalid(self):
        self.assertEqual(unit_price(21500, 10, "butir"), (2150.0, "per pcs", "count:pcs"))
        self.assertIsNone(unit_price(1000, 0, "g"))
        self.assertIsNone(unit_price(None, 5, "g"))
        self.assertIsNone(unit_price(1000, 5, "bunch"))


class PackSizes(unittest.TestCase):
    def test_multipack(self):
        self.assertEqual(parse_size("2 x 250 g"), (500.0, "g"))

    def test_range_and_single(self):
        self.assertEqual(parse_size_range("450 - 500 gram / pack"), (450.0, 500.0, "gram"))
        self.assertEqual(parse_size_range("1 kg / pack"), (1.0, 1.0, "kg"))
        self.assertIsNone(parse_size_range("no size here"))

    def test_nett_weight_is_ignored(self):
        self.assertEqual(parse_size_range("220 - 280 gram / pack Nett 132gr"), (220.0, 280.0, "gram"))
        self.assertIsNone(parse_size_range("Nett 132gr"))

    def test_size_in_range(self):
        self.assertTrue(size_in_range(475, "g", 450, 500, "gram"))
        self.assertTrue(size_in_range(1000, "g", 1, 1, "kg"))
        self.assertFalse(size_in_range(250, "g", 132, 132, "g"))
        self.assertFalse(size_in_range(10, "pcs", 10, 10, "g"))


class Names(unittest.TestCase):
    def test_name_score(self):
        self.assertGreater(name_score("Bawang Putih", "Bawang Putih 100 gram"), 0.75)
        self.assertLess(name_score("Bawang Putih", "Cabai Rawit Merah"), 0.5)

    def test_norm_chip(self):
        self.assertEqual(norm_chip("175 gr"), norm_chip("175gr"))
        self.assertNotEqual(norm_chip("Coklat"), norm_chip("Vanila"))


if __name__ == "__main__":
    unittest.main()
