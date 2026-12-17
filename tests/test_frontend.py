import json
import os
import re
import unittest

import jsrun
from finance import accounts, money


def luminance(colour):
    channels = [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(one, two):
    high, low = sorted((luminance(one), luminance(two)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def tokens(selector):
    with open(os.path.join(jsrun.STATIC, "style.css"), encoding="utf-8") as handle:
        block = re.search(r"^%s \{(.*?)\}" % re.escape(selector), handle.read(), re.M | re.S).group(1)
    return dict(re.findall(r"--([\w-]+):\s*(#[0-9a-fA-F]{6})", block))


class ThemeTests(unittest.TestCase):
    def test_text_contrast_in_both_themes(self):
        for selector in (":root", ':root[data-theme="light"]'):
            colour = tokens(selector)
            for ground in ("page", "surface", "surface-2"):
                for text in ("text", "muted", "accent", "good", "bad"):
                    with self.subTest(theme=selector, text=text, ground=ground):
                        self.assertGreaterEqual(contrast(colour[text], colour[ground]), 4.5)
            with self.subTest(theme=selector, text="on-accent"):
                self.assertGreaterEqual(contrast(colour["on-accent"], colour["accent"]), 4.5)
            for kind in accounts.TYPES:
                with self.subTest(theme=selector, icon=kind):
                    self.assertGreaterEqual(contrast(colour["type-" + kind], colour["surface"]), 3)


@unittest.skipUnless(jsrun.NODE, "Node is not installed")
class ScriptTests(unittest.TestCase):
    def test_an_icon_for_every_type(self):
        icons = jsrun.run("icons.js", "%s.map(icon)" % json.dumps(accounts.TYPES))
        self.assertTrue(all(svg.startswith("<svg") and "<path" in svg for svg in icons))
        self.assertEqual(len(set(icons)), len(accounts.TYPES))

    def test_ring_escapes_its_label_and_stays_in_range(self):
        nasty, over = jsrun.run("icons.js", """[ring(50, '"><img src=x onerror=1>'), ring(250, "x")]""")
        self.assertNotIn("<img", nasty)
        self.assertIn("&lt;img", nasty)
        self.assertIn('stroke-dasharray="100 100"', over)

    def test_browser_amounts_match_the_server(self):
        texts = ["1.2k", "2m", "£1,200", "-1k", "1.2.3k", "k", "", "  ", "1234.5", "-£5.20", "abc",
                 "1.234", "1.23456k", "1.234567k", "3 K", "1000000000000m", "0.07", "12.", "--1"]
        expected = []
        for text in texts:
            try:
                expected.append(money.parse_pence(text))
            except ValueError:
                expected.append(None)
        self.assertEqual(jsrun.run("amount.js", "%s.map(parsePence)" % json.dumps(texts)), expected)

    def test_browser_unit_prices_match_the_server(self):
        texts = ["65.432", "£0.0123", "1,234", "0", "1.5k", "2M", "-1", "abc", "", "1.2.3", "1e3",
                 "1000000000000", "12.", "0.123456789"]
        expected = []
        for text in texts:
            try:
                expected.append(money.parse_unit_price(text))
            except ValueError:
                expected.append(None)
        for got, want in zip(jsrun.run("amount.js", "%s.map(parseUnitPrice)" % json.dumps(texts)), expected):
            if want is None:
                self.assertIsNone(got)
            else:
                self.assertAlmostEqual(got, want, places=6)

    def test_providers(self):
        providers = jsrun.run("provider-list.js", "PROVIDERS")
        self.assertIn("Monzo", providers)
        self.assertEqual(len(providers), len(set(providers)))


if __name__ == "__main__":
    unittest.main()
