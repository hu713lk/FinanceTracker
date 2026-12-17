import unittest

from base import DbCase
from finance import accounts, api, debt, portfolio, targets


class PayoffTests(unittest.TestCase):
    def test_no_interest(self):
        result = debt.payoff(120_000, 0.0, 10_000)
        self.assertEqual((result["months"], result["total_interest_pence"]), (12, 0))
        self.assertEqual(result["series"][0], {"month": 0, "balance_pence": 120_000})
        self.assertEqual(result["series"][-1], {"month": 12, "balance_pence": 0})

    def test_interest_and_overpaying(self):
        plain = debt.payoff(100_000, 0.12, 10_000)
        self.assertEqual(plain["months"], 11)
        self.assertTrue(5800 <= plain["total_interest_pence"] <= 6000, plain["total_interest_pence"])
        faster = debt.payoff(100_000, 0.12, 10_000, extra_monthly_pence=10_000)
        self.assertLess(faster["months"], 11)
        self.assertLess(faster["total_interest_pence"], plain["total_interest_pence"])

    def test_never_paid_off(self):
        for payment in (500, 2_000, 0):  # below and exactly the first month's interest
            result = debt.payoff(100_000, 0.24, payment)
            self.assertIsNone(result["months"])
            self.assertEqual(len(result["series"]), 601)
        self.assertIsNone(debt.payoff(100_000, 0.0, 100)["months"])  # over 600 months

    def test_nothing_owed(self):
        for balance in (0, -500):
            self.assertEqual(debt.payoff(balance, 0.2, 100),
                             {"months": 0, "total_interest_pence": 0,
                              "series": [{"month": 0, "balance_pence": 0}]})

    def test_forty_year_mortgage(self):
        result = debt.payoff(20_000_000, 0.05, 96_440)
        self.assertTrue(470 <= result["months"] <= 480, result["months"])

    def test_bad_numbers(self):
        for args in ((1, -0.1, 1), (1, float("nan"), 1), (1, 0.1, -1), (1, 0.1, 1, -1)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                debt.payoff(*args)


class PortfolioDebtTests(DbCase):
    def make(self, name, kind, pence):
        return accounts.create_account(self.conn, name, kind, opening_pence=pence, date="2026-12-01")

    def end(self, **kwargs):
        return portfolio.project_portfolio(self.conn, 1, **kwargs)["months"]

    def test_card_with_terms_is_paid_down(self):
        card = self.make("Card", "credit_card", 50_000)
        flat = self.end()[5]["net_pence"]
        debt.set_terms(self.conn, card, 0.0, 10_000)
        self.assertEqual(self.end()[5]["net_pence"], flat + 50_000)
        self.assertEqual(portfolio.project_portfolio(self.conn, 1)["by_type_end"]["credit_card"], 0)

    def test_mortgage_amortises_and_card_without_terms_stays_flat(self):
        self.make("Card", "credit_card", 50_000)
        mortgage = self.make("M", "mortgage", 10_000_000)
        debt.set_terms(self.conn, mortgage, 0.0, 100_000)
        series = self.end()
        self.assertEqual(series[0]["net_pence"], -10_050_000)
        self.assertEqual(series[12]["net_pence"], -8_850_000)

    def test_zero_payment_means_unknown_and_is_held_flat(self):
        card = self.make("Card", "credit_card", 50_000)
        debt.set_terms(self.conn, card, 0.4, 0, credit_limit_pence=100_000)
        self.assertEqual(self.end()[12]["net_pence"], -50_000)

    def test_overpayment_what_if(self):
        card = self.make("Card", "credit_card", 120_000)
        plain = self.make("Plain", "loan", 100)
        debt.set_terms(self.conn, card, 0.0, 10_000)
        self.assertEqual(self.end(extra_monthly={card: 10_000})[6]["net_pence"], -100)
        with self.assertRaises(ValueError):
            self.end(extra_monthly={plain: 100})

    def test_horizon_longer_than_the_schedule(self):
        card = self.make("Card", "credit_card", 100_000)
        debt.set_terms(self.conn, card, 0.1, 1)  # never paid off: 600 months of schedule
        self.assertEqual(len(portfolio.project_portfolio(self.conn, 60)["months"]), 721)

    def test_goal_saving_does_not_go_into_property(self):
        self.make("Home", "property", 10_000_000)
        saver = self.make("Saver", "current_savings", 100)
        target = targets.create(self.conn, "T", 50_000_000, "2036-12-17")
        seen = []
        real = portfolio.project_portfolio

        def spy(conn, years, inflation=0.0, rate_shift=0.0, extra_monthly=None, **rest):
            seen.extend(extra_monthly or {})
            return real(conn, years, inflation, rate_shift, extra_monthly, **rest)

        targets.project_portfolio = spy
        self.addCleanup(setattr, targets, "project_portfolio", real)
        targets.status(self.conn, target, "2026-12-17")
        self.assertEqual(set(seen), {saver})

    def test_routes(self):
        def get(path, query=None):
            return api.dispatch(self.conn, "GET", path, query or {}, {})

        card = self.make("Card", "credit_card", 100_000)
        path = "/api/accounts/%d/payoff" % card
        self.assertEqual(get(path)[0], 400)  # no terms yet
        debt.set_terms(self.conn, card, 0.12, 10_000)
        body = get(path)[1]
        self.assertEqual((body["months"], body["balance_pence"], body["terms"]["apr"]), (11, 100_000, 12.0))
        self.assertLess(get(path, {"extra": "100"})[1]["months"], 11)
        self.assertEqual(get(path, {"extra": "-1"})[0], 400)
        self.assertEqual(get("/api/accounts/%d/payoff" % self.make("B", "current_savings", 1))[0], 400)
        entry = get("/api/portfolio")[1]["assumptions"]
        self.assertEqual(next(a for a in entry if a["account_id"] == card)["terms"]["apr"], 12.0)


if __name__ == "__main__":
    unittest.main()
