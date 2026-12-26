import datetime
import unittest

from base import DbCase
from finance import accounts, api, assumptions, csvio, income, portfolio, retirement, settings, targets

TODAY = datetime.date.today().isoformat()


def born(years, months=0):
    today = datetime.date.today()
    index = today.year * 12 + today.month - 1 - years * 12 - months
    return datetime.date(index // 12, index % 12 + 1, min(today.day, 28)).isoformat()


class PlanTests(DbCase):
    def setUp(self):
        super().setUp()
        self.pot = accounts.create_account(self.conn, "ISA", "stocks_isa", opening_pence=12_000_000, date=TODAY)
        assumptions.set(self.conn, self.pot, 0.0, 0)

    def plan(self, **changes):
        values = dict(date_of_birth=born(60), retire_age=55, annual_spending_pence=1_200_000,
                      plan_to_age=95)
        values.update(changes)
        retirement.set_plan(self.conn, **values)

    def test_not_configured(self):
        self.assertIsNone(retirement.get_plan(self.conn))
        self.assertEqual(retirement.run(self.conn, TODAY, 0.025), {"configured": False})

    def test_retiring_now(self):
        self.plan()
        result = retirement.run(self.conn, TODAY, 0.0)
        self.assertEqual((result["months_to_retirement"], result["pot_at_retirement_pence"]), (0, 12_000_000))
        self.assertAlmostEqual(result["depleted_age"], 70, delta=0.2)
        self.assertFalse(result["lasts_to_plan_age"])
        self.assertEqual(result["sustainable_income_today_pence"], 480_000)
        self.assertEqual(result["state_pension_start_age"], 67)
        self.assertAlmostEqual(result["series"][0]["age"], 60, delta=0.1)

    def test_retiring_later_is_shown_in_todays_money(self):
        self.plan(date_of_birth=born(40), retire_age=50)
        assumptions.set(self.conn, self.pot, 0.0, 10_000)
        result = retirement.run(self.conn, TODAY, 0.025)
        months = result["months_to_retirement"]
        self.assertAlmostEqual(months, 120, delta=1)
        self.assertEqual(result["pot_at_retirement_pence"], 12_000_000 + 10_000 * months)
        self.assertEqual(result["pot_at_retirement_today_pence"],
                         round(result["pot_at_retirement_pence"] / 1.025 ** (months / 12)))
        self.assertEqual(result["series"][0]["balance_today_pence"], result["pot_at_retirement_today_pence"])

    def test_past_the_plan_age_and_no_money(self):
        self.plan(date_of_birth=born(99))
        result = retirement.run(self.conn, TODAY, 0.0)
        self.assertEqual((result["lasts_to_plan_age"], len(result["series"])), (True, 1))
        accounts.delete_account(self.conn, self.pot)
        self.plan()
        result = retirement.run(self.conn, TODAY, 0.0)
        self.assertEqual((result["pot_at_retirement_pence"], result["lasts_to_plan_age"]), (0, False))

    def test_only_liquid_assets_make_the_pot(self):
        accounts.create_account(self.conn, "Home", "property", opening_pence=30_000_000, date=TODAY)
        accounts.create_account(self.conn, "Loan", "mortgage", opening_pence=10_000_000, date=TODAY)
        self.plan()
        self.assertEqual(retirement.run(self.conn, TODAY, 0.0)["pot_at_retirement_pence"], 12_000_000)
        result = portfolio.project_portfolio(self.conn, 1, drawing=retirement.drawing(self.conn, TODAY, 0.0))
        self.assertEqual(result["months"][0]["net_pence"], 32_000_000)
        self.assertEqual(result["by_type_end"]["property"], 30_912_479)  # still grows at 3%

    def test_goals_and_portfolio_stop_paying_in(self):
        assumptions.set(self.conn, self.pot, 0.0, 10_000)
        goal = targets.create(self.conn, "Goal", 100_000_000, "%d-01-01" % (datetime.date.today().year + 30))

        def end(**query):
            query = {"years": "30", **query}
            return api.dispatch(self.conn, "GET", "/api/portfolio", query, {})[1]["end_pence"]

        def goal_end():
            return targets.status(self.conn, goal, TODAY)["projected_pence"]
        self.assertIsNone(retirement.drawing(self.conn, TODAY))
        self.assertEqual(end(), 12_000_000 + 10_000 * 360)
        self.assertGreater(goal_end(), 12_000_000 + 10_000 * 340)

        self.plan(date_of_birth=born(40), retire_age=50, annual_spending_pence=0)
        months = retirement.months_to_retirement(self.conn, TODAY)
        self.assertAlmostEqual(months, 120, delta=1)
        expected = 12_000_000 + 10_000 * months
        self.assertEqual((end(), goal_end()), (expected, expected))
        self.assertEqual(retirement.run(self.conn, TODAY, 0.0)["pot_at_retirement_pence"], expected)
        self.assertEqual(end(years="5"), 12_000_000 + 10_000 * 60)  # before then, nothing changes
        # A sooner what-if wins; a later one cannot outlast retiring.
        self.assertEqual(end(stop_after="2"), 12_000_000 + 10_000 * 24)
        self.assertEqual(end(stop_after="20"), expected)
        self.assertEqual(end(extra="%d:50" % self.pot), expected + 5_000 * months)
        for bad in ("-1", "nan"):
            self.assertEqual(api.dispatch(self.conn, "GET", "/api/portfolio", {"stop_after": bad}, {})[0], 400)
        # At 200 a month 250,000 takes 54 years, so it is only reached if paying in never stops.
        assumptions.set(self.conn, self.pot, 0.0, 20_000)

        def quarter_million():
            return next(m for m in targets.milestones(self.conn, TODAY)
                        if m["amount_pence"] == 25_000_000)["months_to_reach"]
        self.assertIsNone(quarter_million())
        self.conn.execute("DELETE FROM settings WHERE key = 'retirement_plan'")
        self.assertEqual(quarter_million(), 650)

    def test_every_page_agrees_after_retiring(self):
        settings.update(self.conn, {"inflation": 0})
        assumptions.set(self.conn, self.pot, 0.0, 10_000)
        work = accounts.create_account(self.conn, "Pension", "pension", opening_pence=20_000_000, date=TODAY)
        assumptions.set(self.conn, work, 0.05, 20_000)
        self.plan(date_of_birth=born(55), retire_age=60, annual_spending_pence=3_000_000)
        today = datetime.date.today()
        goal = targets.create(self.conn, "Goal", 1, "%d-%02d-28" % (today.year + 10, today.month))
        month = targets.status(self.conn, goal, TODAY)["months_left"]
        shown = retirement.run(self.conn, TODAY, 0.0)
        page = api.dispatch(self.conn, "GET", "/api/portfolio", {"years": "30"}, {})[1]
        wait = shown["months_to_retirement"]
        for at in (wait, month, 200):
            self.assertAlmostEqual(page["months"][at]["net_pence"],
                                   shown["series"][at - wait]["balance_today_pence"], delta=2)
        self.assertEqual(targets.status(self.conn, goal, TODAY)["projected_pence"],
                         page["months"][month]["net_pence"])
        self.assertLess(page["months"][month]["net_pence"], page["months"][wait]["net_pence"])
        self.assertAlmostEqual((page["depleted_month"] + (55 * 12)) / 12, shown["depleted_age"], delta=0.2)
        self.assertGreater(shown["tax_today_pence"], 0)

    def test_retired_already_spends_and_pays_in_nothing(self):
        assumptions.set(self.conn, self.pot, 0.0, 10_000)
        settings.update(self.conn, {"inflation": 0})
        self.plan()
        result = api.dispatch(self.conn, "GET", "/api/portfolio", {"years": "11"}, {})[1]
        self.assertEqual(result["months"][12]["net_pence"], 12_000_000 - 1_200_000)
        self.assertEqual((result["end_pence"], result["depleted_month"], result["months_to_retirement"]), (0, 120, 0))

    def test_retiring_before_a_pension_opens(self):
        accounts.delete_account(self.conn, self.pot)
        accounts.create_account(self.conn, "Pension", "pension", opening_pence=90_000_000, date=TODAY)
        self.plan(date_of_birth=born(45), retire_age=50)
        result = retirement.run(self.conn, TODAY, 0.0)
        self.assertEqual((result["gap_from_age"], result["pension_age"]), (50.1, 57))
        self.assertAlmostEqual(result["gap_to_age"], 57, delta=0.2)
        self.assertFalse(result["lasts_to_plan_age"])

    def test_tax_follows_the_region_on_the_income_page(self):
        accounts.create_account(self.conn, "Pension", "pension", opening_pence=90_000_000, date=TODAY)
        self.plan(annual_spending_pence=6_000_000)
        english = retirement.run(self.conn, TODAY, 0.0)["tax_today_pence"]
        income.set_plan(self.conn, 0, region="scotland")
        self.assertGreater(retirement.run(self.conn, TODAY, 0.0)["tax_today_pence"], english)

    def test_validation_and_reset(self):
        for bad in (dict(date_of_birth=TODAY), dict(date_of_birth="2999-01-01"), dict(date_of_birth="x"),
                    dict(date_of_birth="1800-01-01"), dict(retire_age=39), dict(retire_age=81),
                    dict(plan_to_age=55), dict(plan_to_age=121), dict(annual_spending_pence=-1),
                    dict(state_pension_annual_pence=-1), dict(state_pension_age=20)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.plan(**bad)
        self.plan()
        csvio.reset(self.conn)
        self.assertIsNone(retirement.get_plan(self.conn))

    def test_routes(self):
        def call(method, path, body=None):
            return api.dispatch(self.conn, method, path, {}, body or {})

        self.assertEqual(call("GET", "/api/retirement")[1], {"configured": False})
        body = {"date_of_birth": born(60), "retire_age": 60, "spending": "12k", "state_pension": "",
                "state_pension_age": 67, "plan_to_age": 95}
        self.assertEqual(call("PUT", "/api/retirement/settings", body)[0], 200)
        result = call("GET", "/api/retirement")[1]
        self.assertEqual((result["configured"], result["plan"]["annual_spending_pence"],
                          result["plan"]["state_pension_annual_pence"]), (True, 1_200_000, 0))
        for bad in (dict(body, retire_age="60"), dict(body, spending="x"), dict(body, plan_to_age=True)):
            self.assertEqual(call("PUT", "/api/retirement/settings", bad)[0], 400)


if __name__ == "__main__":
    unittest.main()
