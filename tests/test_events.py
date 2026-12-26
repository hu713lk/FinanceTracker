"""Events, poor and good markets, the Lifetime ISA bonus and final salary pensions."""
import datetime
import unittest

from base import DbCase
from finance import accounts, api, assumptions, csvio, events, isa, portfolio, retirement, settings
from finance.validate import NotFound

TODAY = datetime.date.today().isoformat()


def day(years=0, months=0):
    today = datetime.date.today()
    index = today.year * 12 + today.month - 1 + years * 12 + months
    return datetime.date(index // 12, index % 12 + 1, min(today.day, 28)).isoformat()


class Case(DbCase):
    def setUp(self):
        super().setUp()
        settings.update(self.conn, {"inflation": 0})

    def add(self, kind, pounds, monthly=0, rate=0.0, name=None):
        account = accounts.create_account(self.conn, name or kind, kind, opening_pence=pounds * 100, date=TODAY)
        assumptions.set(self.conn, account, rate, monthly * 100)
        return account

    def months(self, years=5, **kwargs):
        kwargs.setdefault("drawing", retirement.drawing(self.conn, TODAY))
        self.result = portfolio.project_portfolio(self.conn, years, **kwargs)
        return [m["net_pence"] / 100 for m in self.result["months"]]

    def plan(self, age=60, retire=55, spending=12_000, **kwargs):
        retirement.set_plan(self.conn, day(-age), retire, spending * 100, **kwargs)


class EventTests(Case):
    def test_money_in_and_out_on_its_month(self):
        bank = self.add("current_savings", 10_000)
        events.create(self.conn, TODAY, "money_in", "Gift", day(1), 5_000_00, bank)
        events.create(self.conn, TODAY, "money_out", "Car", day(2), 8_000_00, bank)
        month = [m for m, pounds in enumerate(self.months()) if m]
        series = self.months()
        first = next(m for m in month if series[m] != series[m - 1])
        self.assertAlmostEqual(first, 12, delta=1)
        self.assertEqual((series[first - 1], series[first], series[30], series[60]), (10_000, 15_000, 7_000, 7_000))
        self.assertEqual(self.result["short_events"], [])

    def test_amounts_rise_with_inflation(self):
        bank = self.add("current_savings", 0)
        settings.update(self.conn, {"inflation": 10})
        events.create(self.conn, TODAY, "money_in", "Gift", day(2), 1_000_00, bank)
        self.assertAlmostEqual(self.months()[-1], 1_210, delta=10)
        self.assertAlmostEqual(max(self.months(inflation=0.10)), 1_000, delta=1)

    def test_what_an_account_cannot_cover_is_reported(self):
        bank = self.add("current_savings", 3_000)
        events.create(self.conn, TODAY, "money_out", "Car", day(1), 8_000_00, bank)
        self.assertEqual(self.months()[-1], 0)
        self.assertEqual(self.result["short_events"], [{"name": "Car", "short_pence": 5_000_00}])

    def test_a_break_stops_saving_and_costs_money(self):
        bank = self.add("current_savings", 20_000, monthly=100)
        self.add("pension", 0, monthly=50)
        events.create(self.conn, TODAY, "break", "Baby", day(1), 1_000_00, bank, 6)
        # 60 months of 150, less 6 of them, less 6 of 1,000.
        self.assertEqual(self.months()[-1], 20_000 + 54 * 150 - 6_000)
        events.create(self.conn, TODAY, "break", "Study", day(3), 0, None, 12)
        self.assertEqual(self.months()[-1], 20_000 + 42 * 150 - 6_000)

    def test_after_retiring(self):
        self.add("cash_isa", 24_000)
        bank = self.add("current_savings", 0)
        self.plan()
        self.months()
        self.assertEqual(self.result["depleted_month"], 24)
        events.create(self.conn, TODAY, "money_in", "House sale", day(1), 12_000_00, bank)
        self.months()
        self.assertEqual(self.result["depleted_month"], 36)
        events.create(self.conn, TODAY, "break", "Ignored", day(1), 500_00, bank, 12)
        self.months()
        self.assertEqual(self.result["depleted_month"], 36)

    def test_money_after_running_out_is_a_gap_not_the_end(self):
        bank = self.add("current_savings", 12_000)
        self.plan()
        events.create(self.conn, TODAY, "money_in", "Inheritance", day(3), 120_000_00, bank)
        self.months()
        self.assertEqual(self.result["gap_from_month"], 12)
        self.assertIsNone(self.result["depleted_month"])

    def test_every_page_agrees(self):
        bank = self.add("current_savings", 50_000)
        self.plan(age=50, retire=55)
        events.create(self.conn, TODAY, "money_out", "Roof", day(2), 9_000_00, bank)
        shown = retirement.run(self.conn, TODAY, 0.0)
        wait = shown["months_to_retirement"]
        self.assertEqual(shown["pot_at_retirement_pence"] / 100, 41_000)
        self.assertEqual(self.months(8)[wait], 41_000)

    def test_validation(self):
        home, work = self.add("property", 1), self.add("pension", 1)
        bank = self.add("current_savings", 1)
        for bad in (("other", "x", day(1), 1, bank), ("money_in", " ", day(1), 1, bank),
                    ("money_in", "x", TODAY, 1, bank), ("money_in", "x", "soon", 1, bank),
                    ("money_in", "x", day(1), 0, bank), ("money_in", "x", day(1), 1, home),
                    ("money_out", "x", day(1), 1, work), ("money_in", "x", day(1), 1, None),
                    ("break", "x", day(1), 0, None, None), ("break", "x", day(1), 0, None, 121),
                    ("break", "x", day(1), -1, bank, 5), ("break", "x", day(1), 5, None, 5)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                events.create(self.conn, TODAY, *bad)

    def test_routes_undo_and_reset(self):
        bank = self.add("current_savings", 100)

        def call(method, path, **body):
            return api.dispatch(self.conn, method, path, {}, body)
        self.assertEqual(call("POST", "/api/events", kind="money_in", name="Gift", date=day(1), amount="5k",
                              account_id=str(bank))[0], 200)
        [found] = call("GET", "/api/events")[1]["events"]
        self.assertEqual((found["amount_pence"], found["account_name"], found["passed"]), (5_000_00,
                         "current_savings", False))
        self.assertEqual(call("DELETE", "/api/events/1")[0], 200)
        self.assertEqual(self.months()[-1], 100)
        self.assertEqual(call("POST", "/api/events/1/restore")[0], 200)
        self.assertEqual(self.months()[-1], 5_100)
        accounts.delete_account(self.conn, bank)
        self.assertTrue(events.list_all(self.conn, TODAY)["events"][0]["account_missing"])
        self.assertEqual(self.months()[-1], 0)
        csvio.reset(self.conn)
        with self.assertRaises(NotFound):
            events.delete(self.conn, 1)


class LifetimeIsaTests(Case):
    def test_bonus_up_to_the_limit(self):
        self.add("lifetime_isa", 0, monthly=100)
        self.assertEqual(self.months(1)[-1], 1_500)
        self.add("lifetime_isa", 0, monthly=400, name="Second")
        # 6,000 paid in over the year, with a bonus on 4,000 of it.
        self.assertAlmostEqual(self.months(1)[-1], 7_000, delta=0.2)

    def test_bonus_stops_at_fifty(self):
        self.add("lifetime_isa", 0, monthly=100)
        self.plan(age=48, retire=60)
        wait = self.months(5)
        self.assertAlmostEqual(wait[60], 6_000 + 25 * 24, delta=26)

    def test_limit_on_the_isa_page(self):
        account = self.add("lifetime_isa", 0)
        year = isa.tax_year_label(TODAY)
        isa.add_contribution(self.conn, account, TODAY, 1_000_00)
        found = isa.isa_summary(self.conn, year)["lifetime"]
        self.assertEqual((found["bonus_pence"], found["over_allowance"]), (250_00, False))
        isa.add_contribution(self.conn, account, TODAY, 3_500_00)
        found = isa.isa_summary(self.conn, year)["lifetime"]
        self.assertEqual((found["bonus_pence"], found["over_allowance"]), (1_000_00, True))
        accounts.delete_account(self.conn, account)
        self.assertIsNone(isa.isa_summary(self.conn, year)["lifetime"])

    def test_shown_with_the_assumptions(self):
        self.add("lifetime_isa", 0, monthly=500)
        [row] = api.dispatch(self.conn, "GET", "/api/portfolio", {"years": "0"}, {})[1]["assumptions"]
        self.assertEqual(row["bonus_monthly_pence"], 83_33)


class MarketTests(Case):
    def test_only_investments_move(self):
        self.add("cash_isa", 1_000, rate=0.03)
        plain = self.months()
        self.assertEqual(self.months(market="poor"), plain)
        self.add("stocks_isa", 1_000, rate=0.05)
        poor, typical, good = (self.months(market=m)[-1] for m in ("poor", None, "good"))
        self.assertLess(poor, typical)
        self.assertLess(typical, good)
        self.assertAlmostEqual(good - plain[-1], 1_000 * (1 + 0.07 / 12) ** 60, delta=0.02)

    def test_poor_markets_fall_when_you_retire(self):
        self.add("stocks_isa", 100_000, rate=0.02)
        self.plan(age=60, retire=55)
        series = self.months(market="poor")
        self.assertEqual(series[0], 100_000)
        self.assertEqual(series[1], 70_000 - 1_000)  # 2% less 2 points is no growth

    def test_retirement_page(self):
        self.add("stocks_isa", 100_000, rate=0.04)
        self.plan(age=50, retire=60)
        found = api.dispatch(self.conn, "GET", "/api/retirement", {}, {})[1]
        poor, good = found["markets"]["poor"], found["markets"]["good"]
        self.assertLess(poor["depleted_age"], found["depleted_age"])
        self.assertGreaterEqual(good["left_today_pence"], 0)
        self.assertEqual(poor["points"][0], good["points"][0])
        page = api.dispatch(self.conn, "GET", "/api/portfolio", {"years": "3", "markets": "1"}, {})[1]
        self.assertEqual(len(page["markets"]["poor"]), 37)
        self.assertNotIn("markets", api.dispatch(self.conn, "GET", "/api/portfolio", {"years": "3"}, {})[1])


class FinalSalaryTests(Case):
    def test_pays_from_its_own_age(self):
        self.add("cash_isa", 120_000)
        self.plan(age=60, retire=55, other_pension_annual_pence=6_000_00, other_pension_age=65)
        series = self.months(10)
        self.assertEqual(series[12], 108_000)
        self.assertAlmostEqual(series[120], 120_000 - 60_000 - 30_000, delta=501)

    def test_is_taxed_with_the_state_pension(self):
        self.add("cash_isa", 120_000)
        self.plan(spending=30_000, state_pension_annual_pence=10_000_00, state_pension_age=60,
                  other_pension_annual_pence=8_000_00, other_pension_age=60)
        # 18,000 of income: 5,430 over the allowance at 20% is 1,086. 30,000 + 1,086 - 18,000 is needed.
        self.assertAlmostEqual(self.months(2)[12], 120_000 - 13_086, delta=0.2)

    def test_plans_saved_before_it_existed(self):
        self.add("cash_isa", 1_000)
        self.conn.execute("INSERT INTO settings VALUES ('retirement_plan', ?)", (
            '{"date_of_birth": "%s", "retire_age": 55, "annual_spending_pence": 1200, '
            '"state_pension_annual_pence": 0, "state_pension_age": 67, "plan_to_age": 95}' % day(-60),))
        self.assertTrue(retirement.run(self.conn, TODAY, 0.0)["configured"])
        self.assertEqual(retirement.get_plan(self.conn)["other_pension_annual_pence"], 0)


if __name__ == "__main__":
    unittest.main()
