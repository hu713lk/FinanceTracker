import unittest

from base import DbCase
from finance import api
from finance.projection import project, scenarios


class ProjectTests(unittest.TestCase):
    def test_contributions_only(self):
        self.assertEqual(project(100000, 0.0, 10000, 1)[-1]["balance_pence"], 220000)

    def test_monthly_compounding(self):
        self.assertAlmostEqual(project(1200000, 0.12, 0, 1)[-1]["balance_pence"], 1352190, delta=1)

    def test_zero_and_negative_years(self):
        for years in (0, -3):
            self.assertEqual(project(500, 0.05, 100, years), [{"month": 0, "balance_pence": 500}])

    def test_years_capped_at_sixty(self):
        self.assertEqual(len(project(500, 0.05, 100, 80)), 60 * 12 + 1)

    def test_negative_rate_shrinks(self):
        self.assertLess(project(100000, -0.05, 0, 5)[-1]["balance_pence"], 100000)

    def test_inflation_lowers_value(self):
        plain = project(100000, 0.05, 1000, 10)[-1]["balance_pence"]
        real = project(100000, 0.05, 1000, 10, inflation=0.03)[-1]["balance_pence"]
        self.assertLess(real, plain)

    def test_rejects_silly_rates(self):
        for rate in (-1.0, 1.5, float("nan"), float("inf")):
            with self.subTest(rate=rate), self.assertRaises(ValueError):
                project(100, rate, 0, 1)

    def test_scenarios_spread(self):
        result = scenarios(100000, 0.05, 0, 10)
        ends = [result[k][-1]["balance_pence"] for k in ("low", "base", "high")]
        self.assertEqual(ends, sorted(ends))
        self.assertEqual(result["low"], project(100000, 0.03, 0, 10))

    def test_scenarios_near_the_limits_still_work(self):
        self.assertIn("low", scenarios(100000, -0.98, 0, 1))
        self.assertIn("high", scenarios(100000, 0.99, 0, 1))


class ProjectionRouteTests(DbCase):
    def get(self, **query):
        return api.dispatch(self.conn, "GET", "/api/projection", query, {})

    def test_percentages_and_pound_text(self):
        status, body = self.get(balance="£1,000", rate="0", contribution="100", years="1", inflation="0")
        self.assertEqual(status, 200)
        self.assertEqual(body["base"][-1]["balance_pence"], 220000)
        self.assertEqual(sorted(body), ["base", "high", "low"])
        status, body = self.get(balance="12000", rate="12", contribution="0", years="1")
        self.assertAlmostEqual(body["base"][-1]["balance_pence"], 1352190, delta=1)

    def test_bad_input_is_400(self):
        good = {"balance": "1", "rate": "5", "contribution": "0", "years": "1"}
        for key, value in [("balance", "abc"), ("rate", "x"), ("years", "1.5"), ("rate", "nan"),
                           ("inflation", "500")]:
            with self.subTest(key=key, value=value):
                self.assertEqual(self.get(**dict(good, **{key: value}))[0], 400)


if __name__ == "__main__":
    unittest.main()
