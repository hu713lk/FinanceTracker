"""Student loan balances, plan versus actual, and the second backup folder."""
import datetime
import os
import tempfile
import unittest
import unittest.mock
from contextlib import closing

import server
from base import DbCase
from finance import accounts, api, assumptions, backups, db, forecasts, income, saved, settings, tax

TODAY = datetime.date.today().isoformat()


def ago(days):
    return (datetime.date.today() - datetime.timedelta(days=days)).isoformat()


class LoanTests(DbCase):
    def plan(self, balance=None, interest=0, written_off=None, **changes):
        loans = {} if balance is None else {"plan": {
            "balance_pence": balance * 100, "interest_percent": interest, "written_off": written_off}}
        income.set_plan(self.conn, 40_000_00, loan_plan="plan2", loan_balances=loans, **changes)
        return income._years(income.get_plan(self.conn), [], 10, TODAY, 0.0)

    def test_repayments_stop_when_it_is_paid_off(self):
        yearly = tax.take_home(40_000_00, loan_plan="plan2")["loan_pence"]
        years = self.plan(yearly * 1.5 / 100 // 1)
        self.assertEqual([round(y["pay"]["loan_pence"] / yearly, 2) for y in years[:4]], [1, 0.5, 0, 0])
        free = tax.take_home(40_000_00)["take_home_pence"]
        self.assertEqual(years[2]["pay"]["take_home_pence"], free)
        self.assertEqual(years[0]["pay"]["take_home_pence"], free - yearly)
        self.assertEqual(income.summary(self.conn, TODAY)["loan_ends"], {"plan": {"years": 1, "how": "repaid"}})

    def test_interest_can_outrun_repayments_until_it_is_written_off(self):
        year = max(tax.BASE_YEAR, income._tax_year(TODAY))
        years = self.plan(60_000, 7, year + 4)
        self.assertGreater(years[3]["pay"]["loan_pence"], 0)
        self.assertEqual(years[4]["pay"]["loan_pence"], 0)
        self.assertEqual(income.summary(self.conn, TODAY)["loan_ends"]["plan"], {"years": 4, "how": "written_off"})
        self.plan(60_000, 7)
        self.assertEqual(income.summary(self.conn, TODAY)["loan_ends"], {"plan": None})

    def test_without_a_balance_nothing_changes(self):
        years = self.plan()
        self.assertEqual(years[0]["pay"], years[9]["pay"])
        self.assertGreater(years[9]["pay"]["loan_pence"], 0)

    def test_each_loan_ends_on_its_own(self):
        income.set_plan(self.conn, 40_000_00, loan_plan="plan2", postgraduate=True, loan_balances={
            "postgraduate": {"balance_pence": 100_00, "interest_percent": 0, "written_off": None}})
        years = income._years(income.get_plan(self.conn), [], 3, TODAY, 0.0)
        self.assertEqual(years[1]["pay"]["loan_pence"], tax.take_home(40_000_00, loan_plan="plan2")["loan_pence"])

    def test_what_is_freed_reaches_the_projections(self):
        bank = accounts.create_account(self.conn, "Bank", "current_savings", opening_pence=0, date=TODAY)
        self.plan(100, leftover_account_id=bank)
        paid = income.monthly_by_year(self.conn, [bank], 3, TODAY)[bank]
        self.assertLess(paid[0], paid[1])

    def test_plans_saved_before_it_existed(self):
        self.plan()
        plan = income.get_plan(self.conn)
        del plan["loan_balances"]
        saved.write(self.conn, income.KEY, plan)
        self.assertEqual(income.summary(self.conn, TODAY)["loan_ends"], {})

    def test_route_and_validation(self):
        body = {"salary": "40000", "spending": "1000", "pension_percent": 5, "employer_percent": 3,
                "pension_type": "net_pay", "region": "england", "loan_plan": "plan2",
                "loans": {"plan": {"balance": "30k", "interest": 6.2, "written_off": 2050},
                          "postgraduate": {"balance": "", "interest": None, "written_off": None}}}
        self.assertEqual(api.dispatch(self.conn, "PUT", "/api/income", {}, body)[0], 200)
        self.assertEqual(income.get_plan(self.conn)["loan_balances"], {
            "plan": {"balance_pence": 30_000_00, "interest_percent": 6.2, "written_off": 2050}})
        for loan in ({"balance": "-1", "interest": 1}, {"balance": "1", "interest": None},
                     {"balance": "1", "interest": 21}, {"balance": "1", "interest": 1, "written_off": 1950}):
            with self.subTest(loan=loan):
                self.assertEqual(api.dispatch(self.conn, "PUT", "/api/income", {},
                                              dict(body, loans={"plan": loan}))[0], 400)


class ForecastTests(DbCase):
    def setUp(self):
        super().setUp()
        self.bank = accounts.create_account(self.conn, "Bank", "current_savings", opening_pence=1_000_00, date=TODAY)
        assumptions.set(self.conn, self.bank, 0.0, 100_00)

    def compare(self):
        return forecasts.compare(self.conn, TODAY)

    def test_first_check_in_starts_it(self):
        self.assertIsNone(self.compare()["started"])
        api.dispatch(self.conn, "POST", "/api/checkin", {}, {"date": TODAY, "balances": {str(self.bank): "1000"}})
        found = self.compare()
        self.assertEqual((found["started"], found["main"], found["all"]), (TODAY, None, []))

    def test_ahead_and_behind(self):
        year = [100_000 + 10_000 * month for month in range(61)]  # what 1,000 and 100 a month projects
        saved.write(self.conn, forecasts.KEY, [
            {"date": ago(1500), "net_pence": year}, {"date": ago(365), "net_pence": year},
            {"date": ago(60), "net_pence": year}, {"date": ago(10), "net_pence": year}])
        accounts.set_balance(self.conn, self.bank, TODAY, 2_500_00)
        found = self.compare()
        self.assertEqual([f["date"] for f in found["all"]], [ago(60), ago(365), ago(1500)])
        self.assertEqual(found["main"]["date"], ago(365))
        self.assertAlmostEqual(found["main"]["expected_pence"], 2_200_00, delta=20_00)
        self.assertAlmostEqual(found["main"]["difference_pence"], 300_00, delta=20_00)

    def test_judged_on_the_newest_balance(self):
        with self.conn:
            self.conn.execute("UPDATE snapshots SET date = ?", (ago(100),))
        saved.write(self.conn, forecasts.KEY, [{"date": ago(130), "net_pence": [0] + [3_000] * 60}])
        self.assertEqual((self.compare()["as_of"], self.compare()["main"]["days"]), (ago(100), 30))

    def test_one_a_month_and_only_so_many(self):
        for month in range(1, 13):
            for year in (2022, 2023, 2024, 2025):
                forecasts.record(self.conn, "%d-%02d-05" % (year, month))
        forecasts.record(self.conn, "2025-12-20")
        kept = saved.read(self.conn, forecasts.KEY, [])
        self.assertEqual((len(kept), kept[0]["date"], kept[-1]["date"]), (36, "2023-01-05", "2025-12-20"))


class SecondFolderTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = os.path.join(tmp.name, "app", "finance.db")
        self.other = os.path.join(tmp.name, "other")
        os.makedirs(os.path.dirname(self.db))
        os.makedirs(self.other)
        with closing(db.open_database(self.db)) as conn:
            accounts.create_account(conn, "Bank", "current_savings", opening_pence=100)
        self.inside = os.path.join(self.other, "Finance Tracker backups")

    def call(self, method, path, **body):
        with closing(db.connect(self.db)) as conn:
            return api.dispatch(conn, method, path, {}, body)

    def test_copies_are_made_and_match(self):
        self.assertEqual(self.call("POST", "/api/backups")[1]["second_copy"], "none")
        self.assertEqual(self.call("PUT", "/api/backups/folder", folder='"%s"' % self.other)[1]["second_copy"], "made")
        made = self.call("POST", "/api/backups")[1]
        self.assertEqual(made["second_copy"], "made")
        with open(os.path.join(self.inside, made["name"]), "rb") as copy, open(
                os.path.join(backups.folder_for(self.db), made["name"]), "rb") as first:
            self.assertEqual(copy.read(), first.read())
        backups.validate_backup(os.path.join(self.inside, made["name"]))
        self.assertEqual(self.call("GET", "/api/backups")[1]["second_folder"], os.path.realpath(self.other))

    def test_a_missing_drive_warns_and_is_caught_up_later(self):
        self.call("PUT", "/api/backups/folder", folder=self.other)
        away = self.other + "-unplugged"
        os.rename(self.other, away)
        made = self.call("POST", "/api/backups")[1]
        self.assertEqual(made["second_copy"], "failed")
        self.assertFalse(os.path.exists(self.other))
        warnings = []
        with open(os.devnull, "w") as quiet, unittest.mock.patch("sys.stderr", quiet):
            server._weekly_backup(self.db, warnings)
        self.assertIn("second folder", warnings[0])
        os.rename(away, self.other)
        warnings = []
        server._weekly_backup(self.db, warnings)
        self.assertEqual(warnings, [])
        self.assertIn(made["name"], os.listdir(self.inside))

    def test_only_its_own_folder_is_tidied(self):
        names = ["finance-202601%02d-120000-auto.db" % n for n in range(1, 13)]
        for name in names:
            with open(os.path.join(self.other, name), "w") as handle:
                handle.write("mine")
        self.call("PUT", "/api/backups/folder", folder=self.other)
        self.call("POST", "/api/backups")
        self.assertEqual(sorted(n for n in os.listdir(self.other) if n.endswith(".db")), names)

    def test_refused_and_removed(self):
        for bad in ("relative", os.path.join(self.other, "missing"), os.path.dirname(self.db),
                    os.path.join(os.path.dirname(self.db), "")):
            with self.subTest(bad=bad):
                self.assertEqual(self.call("PUT", "/api/backups/folder", folder=bad)[0], 400)
        self.call("PUT", "/api/backups/folder", folder=self.other)
        self.call("PUT", "/api/backups/folder", folder="")
        self.assertIsNone(backups.second_folder(self.db))


if __name__ == "__main__":
    unittest.main()
