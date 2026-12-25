import datetime
import unittest

from base import DbCase
from finance import (accounts, api, assumptions, csvio, debt, income, pension, portfolio, recurring,
                     retirement, sample, settings, targets)

TODAY = datetime.date.today().isoformat()
# 40,000 in England with 5% by salary sacrifice: 30,879.60 a year.
TAKE_HOME = 2_573_30


class IncomeTests(DbCase):
    def setUp(self):
        super().setUp()
        self.bank = self.add("Bank", "current_savings", 1_000_00)
        self.isa = self.add("ISA", "stocks_isa", 5_000_00, monthly=200_00)
        self.pension = self.add("Pension", "pension", 10_000_00, monthly=111_00)
        pension.set_employer_contribution(self.conn, self.pension, 222_00)

    def add(self, name, kind, pence, monthly=0):
        account = accounts.create_account(self.conn, name, kind, opening_pence=pence, date=TODAY)
        assumptions.set(self.conn, account, 0.0, monthly)
        return account

    def plan(self, **changes):
        values = dict(salary_pence=40_000_00, spending_monthly_pence=1_500_00, pension_percent=5,
                      employer_percent=3, pension_account_id=self.pension, leftover_account_id=self.bank)
        values.update(changes)
        income.set_plan(self.conn, **values)

    def summary(self, years=20):
        return income.summary(self.conn, TODAY, years)

    def by_year(self, years=1):
        ids = [self.bank, self.isa, self.pension]
        return income.monthly_by_year(self.conn, ids, years, TODAY)

    def gain(self, years=1, **kwargs):
        result = portfolio.project_portfolio(self.conn, years, **kwargs)
        return result["end_pence"] - result["start_pence"]

    def test_left_over_and_where_it_goes(self):
        self.plan()
        now = self.summary()["now"]
        self.assertEqual(now["take_home_monthly_pence"], TAKE_HOME)
        self.assertEqual(now["leftover_monthly_pence"], TAKE_HOME - 1_500_00 - 200_00)
        self.assertEqual(self.by_year(), {
            self.bank: [873_30], self.isa: [200_00],
            self.pension: [166_67 + 100_00]})  # replaces 111 + 222, not on top

    def test_nothing_is_counted_twice(self):
        # Everything earned is either taxed, spent or saved exactly once.
        self.plan()
        saved = sum(pence[0] for pence in self.by_year().values())
        self.assertEqual(saved, TAKE_HOME - 1_500_00 + 166_67 + 100_00)
        self.assertEqual(self.gain(), saved * 12)

    def test_regular_payments_on_the_pension_are_replaced_too(self):
        recurring.create(self.conn, self.pension, 300_00, 1, TODAY)
        recurring.create(self.conn, self.pension, 400_00, 1, TODAY, source="employer")
        self.plan()
        self.assertEqual(self.by_year()[self.pension], [266_67])
        self.assertEqual(self.summary()["now"]["committed_monthly_pence"], 200_00)

    def test_another_pension_you_pay_yourself_still_counts(self):
        other = self.add("SIPP", "pension", 0, monthly=50_00)
        pension.set_employer_contribution(self.conn, other, 70_00)  # not from your pocket
        self.plan()
        self.assertEqual(self.summary()["now"]["committed_monthly_pence"], 250_00)

    def test_relief_at_source_saves_more_than_leaves_your_pay(self):
        self.plan(pension_type="relief_at_source")
        now = self.summary()["now"]
        self.assertEqual((now["pay"]["pension_paid_pence"], now["own_pension_monthly_pence"]), (1_600_00, 166_67))

    def test_debt_payments_come_off_until_the_debt_clears(self):
        loan = accounts.create_account(self.conn, "Loan", "loan", opening_pence=1_200_00, date=TODAY)
        self.plan()
        without = self.by_year()[self.bank][0]
        debt.set_terms(self.conn, loan, 0.0, 100_00)
        self.assertEqual(self.by_year(2)[self.bank], [without - 100_00, without])

    def test_overspending_adds_nothing(self):
        self.plan(spending_monthly_pence=3_000_00)
        result = self.summary()
        self.assertLess(result["now"]["leftover_monthly_pence"], 0)
        self.assertEqual(result["overspend_in_years"], 0)
        self.assertEqual(self.by_year()[self.bank], [0])
        self.plan(spending_monthly_pence=3_000_00, pay_rise_percent=20)  # not even once pay catches up
        self.assertEqual(set(self.by_year(30)[self.bank]), {0})

    def test_pay_rise_and_inflation(self):
        settings.update(self.conn, {"inflation": 10})
        self.plan(pay_rise_percent=0)
        years = income._years(income.get_plan(self.conn), [], 3, TODAY, 0.10)
        self.assertEqual([y["spending_monthly_pence"] for y in years], [1_500_00, 1_650_00, 1_815_00])
        result = self.summary()
        self.assertGreater(result["overspend_in_years"], 0)  # pay is frozen, so prices catch up
        after = self.by_year(20)[self.bank]
        self.assertEqual(after[-1], 0)
        self.assertTrue(all(a >= b for a, b in zip(after, after[1:4])))

        settings.update(self.conn, {"inflation": 0})
        self.plan(pay_rise_percent=5)
        paid = self.by_year(3)
        self.assertEqual(paid[self.pension], [266_67, 280_00, 294_00])
        self.assertGreater(paid[self.bank][1], paid[self.bank][0])

    def test_without_a_pay_rise_every_year_is_the_same(self):
        settings.update(self.conn, {"inflation": 10})
        self.plan()
        self.assertEqual(len(set(self.by_year(30)[self.bank])), 1)
        self.assertIsNone(self.summary()["leftover_by_year"])

    def test_switched_off_changes_nothing(self):
        before = portfolio.project_portfolio(self.conn, 10)
        self.plan()
        self.assertNotEqual(portfolio.project_portfolio(self.conn, 10), before)
        income.set_enabled(self.conn, False)
        self.assertEqual(portfolio.project_portfolio(self.conn, 10), before)
        self.plan(salary_pence=50_000_00)  # editing does not switch it back on
        self.assertEqual(portfolio.project_portfolio(self.conn, 10), before)

    def test_goals_and_retirement_follow(self):
        goal = targets.create(self.conn, "Goal", 1_000_000_00, "2090-01-01")
        born = "%d-01-01" % (datetime.date.today().year - 40)
        retirement.set_plan(self.conn, born, 60, 1)

        def seen():
            return (targets.status(self.conn, goal, TODAY)["projected_pence"],
                    retirement.run(self.conn, TODAY, 0.0)["pot_at_retirement_pence"])
        before = seen()
        self.plan()
        self.assertTrue(all(new > old for new, old in zip(seen(), before)))

    def test_pay_stops_when_contributions_stop(self):
        self.plan()
        self.assertEqual(self.gain(2, stop_contributions_after_years=1), self.gain(1))

    def test_deleted_or_changed_accounts_are_left_out(self):
        self.plan()
        accounts.delete_account(self.conn, self.bank)
        result = self.summary()
        self.assertIsNone(result["leftover_account"])
        accounts.update_account(self.conn, self.pension, type="other_holding")
        self.assertIsNone(self.summary()["pension_account"])
        portfolio.project_portfolio(self.conn, 1)
        accounts.restore_account(self.conn, self.bank)
        self.assertEqual(self.summary()["leftover_account"]["id"], self.bank)

    def test_allowance_warnings(self):
        self.plan()
        result = self.summary()
        self.assertEqual((result["over_isa_allowance"], result["over_pension_allowance"]), (False, False))
        self.plan(salary_pence=150_000_00, pension_percent=40, leftover_account_id=self.isa)
        result = self.summary()
        self.assertEqual((result["over_isa_allowance"], result["over_pension_allowance"]), (True, True))

    def test_rates_go_out_of_date(self):
        self.assertFalse(income.summary(self.conn, "2027-04-05")["rates_outdated"])
        self.assertTrue(income.summary(self.conn, "2027-04-06")["rates_outdated"])

    def test_bad_plans_are_refused(self):
        card = accounts.create_account(self.conn, "Card", "credit_card")
        for bad in (dict(salary_pence=-1), dict(pension_percent=101), dict(pension_percent=float("nan")),
                    dict(employer_percent=True), dict(pay_rise_percent=21), dict(pension_type="x"),
                    dict(region="france"), dict(loan_plan="plan3"), dict(postgraduate=1),
                    dict(pension_account_id=self.bank), dict(leftover_account_id=card)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.plan(**bad)
        self.assertIsNone(income.get_plan(self.conn))

    def test_routes(self):
        def call(method, path, body=None, query=None):
            return api.dispatch(self.conn, method, path, query or {}, body or {})

        self.assertIs(call("GET", "/api/income")[1]["configured"], False)
        self.assertEqual(call("PUT", "/api/income/enabled", {"enabled": True})[0], 400)
        body = {"salary": "40k", "bonus": "", "spending": "1,500", "pension_percent": 5,
                "employer_percent": 3, "pension_type": "salary_sacrifice", "region": "england",
                "loan_plan": "", "postgraduate": False, "pension_account_id": str(self.pension),
                "leftover_account_id": self.bank, "pay_rise_percent": None}
        self.assertEqual(call("PUT", "/api/income", body), (200, {"ok": True}))
        self.assertEqual(call("GET", "/api/income")[1]["now"]["leftover_monthly_pence"], 873_30)
        listed = {a["account_id"]: a for a in call("GET", "/api/portfolio")[1]["assumptions"]}
        self.assertEqual((listed[self.pension]["projected_monthly_pence"], listed[self.pension]["from_income"]),
                         (266_67, True))
        self.assertNotIn("projected_monthly_pence", listed[self.isa])
        for bad in (dict(body, salary=""), dict(body, pension_percent="5"), dict(body, pay_rise_percent="x"),
                    dict(body, region=None), dict(body, pension_account_id="x")):
            self.assertEqual(call("PUT", "/api/income", bad)[0], 400)
        self.assertEqual(call("PUT", "/api/income/enabled", {"enabled": "yes"})[0], 400)
        self.assertEqual(call("PUT", "/api/income/enabled", {"enabled": False})[0], 200)
        self.assertIs(call("GET", "/api/income")[1]["plan"]["enabled"], False)

    def test_retired_already(self):
        retirement.set_plan(self.conn, "1950-01-01", 60, 1)
        self.plan()
        self.assertEqual(api.dispatch(self.conn, "GET", "/api/income", {}, {})[0], 200)

    def test_reset_and_sample(self):
        self.plan(pension_account_id=None, leftover_account_id=None)
        csvio.reset(self.conn)
        self.assertIsNone(income.get_plan(self.conn))
        income.set_plan(self.conn, 1)
        with self.assertRaises(ValueError):  # leaving the sample would wipe it
            sample.load(self.conn, TODAY)


if __name__ == "__main__":
    unittest.main()
