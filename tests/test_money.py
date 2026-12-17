import unittest

from finance import money


class ParsePenceTests(unittest.TestCase):
    def test_accepts_common_formats(self):
        cases = {"£1,234.5": 123450, "1234": 123400, "1,234.50": 123450,
                 "-5.20": -520, " £ 12 ": 1200, "-£5": -500, "0.07": 7}
        for text, pence in cases.items():
            with self.subTest(text=text):
                self.assertEqual(money.parse_pence(text), pence)

    def test_thousands_and_millions(self):
        cases = {"1.2k": 120000, "2m": 200000000, "-1k": -100000, "£1,200": 120000,
                 "2.5K": 250000, "1.25M": 125000000, "1.23456k": 123456, "3 k": 300000}
        for text, pence in cases.items():
            with self.subTest(text=text):
                self.assertEqual(money.parse_pence(text), pence)

    def test_rejects_bad_suffixes(self):
        for text in ["1.2.3k", "k", "m", "-k", "1kk", "k1", "1.234567k", "1000000000000m", "1.k.", "1b"]:
            with self.subTest(text=text):
                with self.assertRaisesRegex(ValueError, "Enter an amount like 1234.50"):
                    money.parse_pence(text)

    def test_rejects_bad_input_with_clear_message(self):
        for text in ["abc", "", "1.234", "--5", "1e3", "nan", "9" * 30, None, 12.5, "١٢"]:
            with self.subTest(text=text):
                with self.assertRaisesRegex(ValueError, "Enter an amount like 1234.50"):
                    money.parse_pence(text)


class FormatTests(unittest.TestCase):
    def test_format_gbp(self):
        self.assertEqual(money.format_gbp(123450), "£1,234.50")
        self.assertEqual(money.format_gbp(-5), "-£0.05")


if __name__ == "__main__":
    unittest.main()
