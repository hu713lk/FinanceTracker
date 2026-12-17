import unittest

from finance import money


class ParsePenceTests(unittest.TestCase):
    def test_accepts_common_formats(self):
        cases = {"£1,234.5": 123450, "1234": 123400, "1,234.50": 123450,
                 "-5.20": -520, " £ 12 ": 1200, "-£5": -500, "0.07": 7}
        for text, pence in cases.items():
            with self.subTest(text=text):
                self.assertEqual(money.parse_pence(text), pence)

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
