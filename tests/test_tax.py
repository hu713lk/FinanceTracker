"""Expected figures are worked out by hand from the published 2026/27 rates."""
import unittest

from finance import tax


def pay(salary, **kwargs):
    kwargs["bonus_pence"] = kwargs.pop("bonus", 0) * 100
    return tax.take_home(salary * 100, **kwargs)


class TaxTests(unittest.TestCase):
    def check_tax(self, region, expected):
        for salary, pounds in expected:
            with self.subTest(region=region, salary=salary):
                self.assertEqual(pay(salary, region=region)["tax_pence"], round(pounds * 100))

    def test_income_tax_at_each_band_edge(self):
        expected = [(0, 0), (12_570, 0), (12_571, 0.20), (35_000, 4_486), (50_270, 7_540),
                    (100_000, 27_432), (110_000, 33_432),   # allowance down to 7,570
                    (125_140, 42_516), (150_000, 53_703)]
        for region in ("england", "wales", "northern_ireland"):
            self.check_tax(region, expected)

    def test_scottish_income_tax_at_each_band_edge(self):
        self.check_tax("scotland", [
            (12_570, 0), (16_537, 753.73), (29_526, 3_351.53), (35_000, 4_501.07), (43_662, 6_320.09),
            (75_000, 19_482.05), (125_140, 47_701.55), (150_000, 59_634.35)])

    def test_national_insurance(self):
        for salary, pounds in ((12_570, 0), (35_000, 1_794.40), (50_270, 3_016), (60_000, 3_210.60)):
            with self.subTest(salary=salary):
                self.assertEqual(pay(salary)["insurance_pence"], round(pounds * 100))

    def test_a_bonus_is_charged_in_the_month_it_is_paid(self):
        # 3,000 in eleven months and 15,000 in the other, most of which is over the upper limit.
        result = pay(36_000, bonus=12_000)
        normal = (3_000 - 1_047.5) * 0.08
        big = (50_270 - 12_570) / 12 * 0.08 + (15_000 - 50_270 / 12) * 0.02
        self.assertEqual(result["insurance_pence"], round((11 * normal + big) * 100))
        self.assertEqual(result["tax_pence"], 7_086_00)  # tax is worked out over the year

    def test_student_loan_examples_from_gov_uk(self):
        # Monthly 45, 16, and 45 + 4 for a postgraduate loan with plan 2.
        self.assertEqual(pay(33_000, loan_plan="plan1")["loan_pence"], 45_00 * 12)
        self.assertEqual(pay(36_000, loan_plan="plan4")["loan_pence"], 16_00 * 12)
        self.assertEqual(pay(30_000, loan_plan="plan2", postgraduate=True)["loan_pence"], 49_00 * 12)

    def test_no_loan_below_the_threshold(self):
        for plan, threshold in tax.LOANS.items():
            with self.subTest(plan=plan):
                self.assertEqual(pay(threshold, loan_plan=plan)["loan_pence"], 0)
                self.assertGreater(pay(threshold + 1_000, loan_plan=plan)["loan_pence"], 0)

    def test_pension_types(self):
        # 40,000 with 5%, so 2,000 reaches the pension each way.
        expected = {  # tax, National Insurance, loan, out of pay
            "salary_sacrifice": (5_086, 2_034.40, 97 * 12, 2_000),
            "net_pay": (5_086, 2_194.40, 112 * 12, 2_000),
            "relief_at_source": (5_486, 2_194.40, 112 * 12, 1_600)}
        for kind, figures in expected.items():
            with self.subTest(kind=kind):
                result = pay(40_000, pension_percent=5, pension_type=kind, loan_plan="plan5")
                self.assertEqual(result["pension_saved_pence"], 2_000_00)
                self.assertEqual([result[k] for k in ("tax_pence", "insurance_pence", "loan_pence",
                                                      "pension_paid_pence")],
                                 [round(f * 100) for f in figures])
                self.assertEqual(result["take_home_pence"], round((40_000 - sum(figures)) * 100))

    def test_bonus_does_not_add_to_the_pension(self):
        self.assertEqual(pay(40_000, bonus=10_000, pension_percent=5)["pension_saved_pence"], 2_000_00)

    def test_pension_wins_back_the_personal_allowance(self):
        # 110,000 less 10,000 is taxed as 100,000.
        self.assertEqual(pay(125_000, pension_percent=20)["tax_pence"], 27_432_00)

    def test_bands_are_held_then_rise(self):
        for year in (2026, 2030):
            self.assertEqual(pay(60_000, tax_year=year, inflation=0.05)["tax_pence"], pay(60_000)["tax_pence"])
        self.assertLess(pay(60_000, tax_year=2031, inflation=0.05)["tax_pence"], pay(60_000)["tax_pence"])
        # 5% on everything, once every band has moved, is 5% on the tax too.
        self.assertAlmostEqual(pay(63_000, tax_year=2031, inflation=0.05)["tax_pence"],
                               pay(60_000)["tax_pence"] * 1.05, delta=1)

    def test_loan_thresholds_move_on_their_own_dates(self):
        def loan(plan, year):
            return pay(40_000, loan_plan=plan, tax_year=year, inflation=0.05)["loan_pence"]
        self.assertEqual(loan("plan2", 2029), loan("plan2", 2026))
        self.assertLess(loan("plan2", 2030), loan("plan2", 2029))
        self.assertLess(loan("plan5", 2027), loan("plan5", 2026))

    def test_salary_sacrifice_over_2000_pays_national_insurance_from_2029(self):
        before, after = (pay(40_000, pension_percent=10, tax_year=year) for year in (2028, 2029))
        self.assertEqual(after["insurance_pence"] - before["insurance_pence"], 160_00)  # 8% of 2,000
        self.assertEqual(after["tax_pence"], before["tax_pence"])


if __name__ == "__main__":
    unittest.main()
