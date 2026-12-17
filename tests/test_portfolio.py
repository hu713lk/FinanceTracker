import unittest

from base import DbCase
from finance import accounts, api, assumptions, portfolio


class PortfolioTests(DbCase):
    def setUp(self):
        super().setUp()
        self.a = self.add("A", "current_savings", 100000, 0.0, 10000)
        self.b = self.add("B", "cash_isa", 200000, 0.0, 0)

    def add(self, name, kind, pence, rate=None, monthly=0):
        account = accounts.create_account(self.conn, name, kind, opening_pence=pence, date="2026-12-01")
        if rate is not None:
            assumptions.set(self.conn, account, rate, monthly)
        return account

    def run_it(self, years=1, **kwargs):
        return portfolio.project_portfolio(self.conn, years, **kwargs)

    def test_two_accounts(self):
        result = self.run_it()
        self.assertEqual((result["start_pence"], result["end_pence"]), (300000, 420000))
        self.assertEqual(len(result["months"]), 13)
        self.assertEqual(result["months"][1], {"month": 1, "net_pence": 310000})
        self.assertEqual(result["by_type_end"], {"current_savings": 220000, "cash_isa": 200000})

    def test_card_is_flat_and_subtracted(self):
        self.add("Card", "credit_card", 50000, 0.5, 999)  # assumptions are ignored
        result = self.run_it()
        self.assertEqual(result["end_pence"], 370000)
        self.assertEqual(result["by_type_end"]["credit_card"], 50000)

    def test_what_ifs(self):
        flat = self.run_it()["end_pence"]
        self.assertGreater(self.run_it(rate_shift=0.02)["end_pence"], flat)
        self.assertEqual(self.run_it(extra_monthly={self.a: 5000})["end_pence"], flat + 60000)
        self.assertEqual(self.run_it(stop_contributions_after_years=0.5)["end_pence"], 360000)
        self.assertLess(self.run_it(inflation=0.03)["end_pence"], flat)
        self.assertEqual(self.run_it(inflation=0.0, years=0)["end_pence"], 300000)
        self.assertEqual(len(self.run_it(years=80)["months"]), 721)

    def test_shift_is_kept_inside_the_limits(self):
        assumptions.set(self.conn, self.a, 1.0, 0)
        self.assertGreater(self.run_it(rate_shift=0.03)["end_pence"], 0)

    def test_unknown_extra_account_is_refused(self):
        card = self.add("Card", "credit_card", 1)
        for bad in (999, card):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.run_it(extra_monthly={bad: 100})

    def test_deleted_and_restored(self):
        accounts.delete_account(self.conn, self.b)
        self.assertEqual(self.run_it()["end_pence"], 220000)
        accounts.restore_account(self.conn, self.b)
        self.assertEqual(self.run_it()["end_pence"], 420000)

    def test_no_accounts(self):
        accounts.delete_account(self.conn, self.a)
        accounts.delete_account(self.conn, self.b)
        result = self.run_it(years=2, inflation=0.02)
        self.assertEqual((result["start_pence"], result["end_pence"], result["by_type_end"]), (0, 0, {}))
        self.assertEqual(len(result["months"]), 25)

    def test_route(self):
        def get(**query):
            return api.dispatch(self.conn, "GET", "/api/portfolio", query, {})

        status, body = get(years="1", extra="%d:50" % self.a, stop_after="")
        self.assertEqual((status, body["end_pence"]), (200, 480000))
        self.assertEqual(body["assumptions"][0],
                         {"account_id": self.a, "name": "A", "type": "current_savings",
                          "is_liability": False, "current_pence": 100000, "annual_rate": 0.0,
                          "monthly_contribution_pence": 10000})
        self.assertEqual(get()[1]["months"][-1]["month"], 240)
        self.assertLess(get(years="1", real="1")[1]["end_pence"], 420000)
        self.assertGreater(get(years="1", rate_shift="2")[1]["end_pence"], 420000)
        self.assertEqual(get(years="1", stop_after="0.5")[1]["end_pence"], 360000)
        for bad in ({"years": "x"}, {"rate_shift": "nan"}, {"rate_shift": "x"}, {"extra": "1"},
                    {"extra": "%d:abc" % self.a}, {"extra": "%d:-5" % self.a}, {"extra": "999:1"},
                    {"stop_after": "-1"}, {"stop_after": "inf"}, {"real": "2"}):
            with self.subTest(bad=bad):
                self.assertEqual(get(**bad)[0], 400)


if __name__ == "__main__":
    unittest.main()
