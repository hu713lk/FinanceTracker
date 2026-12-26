"""Expected tax is worked out by hand from the published 2026/27 rates."""
import unittest

from finance import drawdown


def pot(pounds, rate=0.0, pension=False, open_month=0):
    return {"balance_pence": pounds * 100, "rate": rate, "pension": pension, "open_month": open_month}


def run(*pots, spending=12_000, state=0, months=300, **kwargs):
    return drawdown.simulate(list(pots), months, spending * 100, state * 100, **kwargs)


class SavingsTests(unittest.TestCase):
    def test_runs_out_after_ten_years(self):
        result = run(pot(120_000))
        self.assertEqual(result["depleted_month"], 120)
        self.assertEqual(len(result["values"][0]), 301)
        self.assertEqual((result["values"][0][0], result["values"][0][-1]), (12_000_000, 0))
        self.assertEqual((result["tax_today_pence"], result["gap_from_month"]), (0, None))

    def test_state_pension(self):
        self.assertEqual(run(pot(120_000), state=6_000)["depleted_month"], 240)
        self.assertLess(run(pot(120_000), state=6_000, state_pension_month=60)["depleted_month"], 240)
        self.assertIsNone(run(pot(120_000), state=20_000)["depleted_month"])

    def test_inflation_and_offset_raise_the_bill(self):
        soon = run(pot(120_000), inflation=0.03)["depleted_month"]
        self.assertLess(soon, 120)
        self.assertLess(run(pot(120_000), inflation=0.03, start_month=120)["depleted_month"], soon)

    def test_extremes(self):
        self.assertIsNone(run(pot(120_000), spending=0)["depleted_month"])
        self.assertIsNone(run(pot(1_000_000, rate=0.05))["depleted_month"])
        self.assertEqual(run(pot(120_000), spending=10 ** 10)["depleted_month"], 1)
        self.assertEqual(run(pot(-5))["depleted_month"], 1)
        self.assertEqual(run()["depleted_month"], 1)
        self.assertIsNone(run(pot(120_000), months=0)["depleted_month"])

    def test_pots_are_spent_in_proportion_and_an_overdraft_is_left_alone(self):
        values = run(pot(10_000), pot(30_000), pot(-500), months=12)["values"]
        self.assertEqual([v[-1] for v in values], [700_000, 2_100_000, -50_000])


class PensionTaxTests(unittest.TestCase):
    def spent(self, months=12, start=500_000, **kwargs):
        result = run(pot(start, pension=True), months=months, **kwargs)
        return start * 100 - result["values"][0][-1], result["tax_today_pence"]

    def test_tax_is_paid_on_three_quarters(self):
        # 32,336.47 out: 24,252.35 is taxed, less the 12,570 allowance, at 20% = 2,336.47.
        out, tax = self.spent(spending=30_000)
        self.assertAlmostEqual(out, 32_336_47, delta=2)
        self.assertAlmostEqual(tax, 2_336_47, delta=2)

    def test_none_is_due_inside_the_allowance(self):
        self.assertEqual(self.spent(spending=12_000), (12_000_00, 0))

    def test_the_state_pension_uses_the_allowance_first(self):
        # 21,042.35 out: 12,000 + 15,781.76 - 12,570 at 20% = 3,042.35.
        out, tax = self.spent(spending=30_000, state=12_000)
        self.assertAlmostEqual(out, 21_042_35, delta=2)
        self.assertAlmostEqual(tax, 3_042_35, delta=2)

    def test_scottish_rates(self):
        # 11,682 or so of taxable pension: 3,967 at 19% and the rest at 20%.
        out, tax = self.spent(spending=30_000, region="scotland")
        self.assertAlmostEqual(out - tax, 30_000_00, delta=2)
        taxed = out * 0.75 / 100 - 12_570
        self.assertAlmostEqual(tax / 100, 3_967 * 0.19 + (taxed - 3_967) * 0.20, delta=0.05)

    def test_you_can_spend_what_you_asked_for_at_every_income(self):
        for spending in (20_000, 60_000, 95_000, 120_000, 300_000):
            with self.subTest(spending=spending):
                out, tax = self.spent(spending=spending, start=5_000_000, months=6)
                self.assertAlmostEqual(out - tax, spending * 50, delta=2)

    def test_tax_free_cash_stops_at_the_limit(self):
        # 25% of 1,073,100 is the whole 268,275, so tax on later years is higher.
        first = run(pot(9_000_000, pension=True), spending=300_000, months=12)
        later = run(pot(9_000_000, pension=True), spending=300_000, months=60)
        self.assertGreater(later["tax_today_pence"], first["tax_today_pence"] * 5.2)

    def test_other_savings_go_first(self):
        result = run(pot(100_000, pension=True), pot(12_000), months=13)
        self.assertEqual(result["values"][0][12], 10_000_000)
        self.assertEqual(result["values"][1][12], 0)
        self.assertLess(result["values"][0][13], 10_000_000)

    def test_a_locked_pension_leaves_a_gap(self):
        result = run(pot(100_000, pension=True, open_month=24), pot(12_000), months=36)
        self.assertEqual((result["gap_from_month"], result["gap_to_month"]), (13, 23))
        self.assertEqual(result["values"][0][23], 10_000_000)
        self.assertLess(result["values"][0][24], 10_000_000)
        self.assertIsNone(result["depleted_month"])

    def test_pension_age(self):
        for born, retires, age in (("1973-04-05", "2028-04-05", 55), ("1973-04-05", "2028-04-06", 57),
                                   ("1973-04-06", "2028-04-05", 57), ("1960-01-01", "2030-01-01", 57)):
            with self.subTest(born=born, retires=retires):
                self.assertEqual(drawdown.pension_age(born, retires), age)


if __name__ == "__main__":
    unittest.main()
