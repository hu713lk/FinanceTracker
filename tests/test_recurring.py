import datetime
import unittest

from base import DbCase
from finance import accounts, api, assumptions, checkin, isa, migrate, pension, recurring

TODAY = datetime.date.today().isoformat()


class DueDateTests(unittest.TestCase):
    def test_dates(self):
        self.assertEqual(recurring.due_dates("2026-01-05", None, "2026-04-10", 5),
                         ["2026-01-05", "2026-02-05", "2026-03-05", "2026-04-05"])
        self.assertEqual(recurring.due_dates("2026-01-06", "2026-03-05", "2026-04-04", 5), [])
        self.assertEqual(recurring.due_dates("2025-12-20", None, "2026-02-01", 28),
                         ["2025-12-28", "2026-01-28"])
        self.assertEqual(recurring.due_dates("2026-01-05", None, "2027-01-01", 5, "2026-02-28"),
                         ["2026-01-05", "2026-02-05"])
        self.assertEqual(recurring.due_dates("2030-01-01", None, "2026-01-01", 1), [])
        old = recurring.due_dates("0001-01-01", None, "2026-04-10", 5)
        self.assertEqual((len(old), old[-1]), (120, "2026-04-05"))


class RecurringCase(DbCase):
    def setUp(self):
        super().setUp()
        self.isa = accounts.create_account(self.conn, "ISA", "cash_isa", opening_pence=100_000, date="2026-01-01")
        self.bank = accounts.create_account(self.conn, "Bank", "current_savings")

    def paid(self):
        return self.conn.execute("SELECT COUNT(*) FROM contributions").fetchone()[0]


class RecurringTests(RecurringCase):
    def test_applying_twice_changes_nothing(self):
        recurring.create(self.conn, self.isa, 25_000, 5, "2026-01-05")
        self.assertEqual(recurring.apply_due(self.conn, "2026-04-10"), 4)
        self.assertEqual(recurring.apply_due(self.conn, "2026-04-10"), 0)
        self.assertEqual(self.paid(), 4)
        self.assertEqual(isa.isa_summary(self.conn, "2025/26")["used_pence"], 100_000)

    def test_day_is_clamped_and_old_rules_are_bounded(self):
        rule = recurring.create(self.conn, self.isa, 100, 31, "2011-01-01")
        self.assertEqual(recurring.list_rules(self.conn)[0]["day_of_month"], 28)
        self.assertEqual(recurring.apply_due(self.conn, "2026-04-10"), 120)
        self.assertEqual(recurring.apply_due(self.conn, "2026-04-10"), 0)
        self.assertEqual(recurring.list_rules(self.conn, self.isa)[0]["id"], rule)

    def test_pension_rules_record_their_source(self):
        work = accounts.create_account(self.conn, "Work", "pension")
        recurring.create(self.conn, work, 300, 1, "2026-05-01", "2026-05-31", "employer")
        self.assertEqual(recurring.apply_due(self.conn, "2026-12-01"), 1)
        self.assertEqual(pension.allowance_summary(self.conn, "2026/27")["employer_pence"], 300)

    def test_other_accounts_record_nothing_but_still_project(self):
        assumptions.set(self.conn, self.bank, 0.0, 111)
        recurring.create(self.conn, self.bank, 5_000, 1, "2026-01-01")
        self.assertEqual(recurring.apply_due(self.conn, TODAY), 0)
        self.assertEqual(self.paid(), 0)
        self.assertEqual(assumptions.total_monthly_pence(self.conn, self.bank), 5_000)

    def test_total_uses_active_rules_then_adds_the_employer(self):
        work = accounts.create_account(self.conn, "Work", "pension")
        assumptions.set(self.conn, work, 0.0, 1_000)
        pension.set_employer_contribution(self.conn, work, 200)
        recurring.create(self.conn, work, 7, 1, "2020-01-01", "2020-02-01")   # ended
        recurring.create(self.conn, work, 7, 1, "2999-01-01")                 # not started
        self.assertEqual(assumptions.total_monthly_pence(self.conn, work), 1_200)
        recurring.create(self.conn, work, 30, 1, "2020-01-01")
        recurring.create(self.conn, work, 40, 2, "2020-01-01")
        self.assertEqual(assumptions.total_monthly_pence(self.conn, work), 270)
        recurring.create(self.conn, work, 500, 1, "2020-01-01", source="employer")
        self.assertEqual(assumptions.total_monthly_pence(self.conn, work), 570)

    def test_suggested_balance(self):
        self.assertIsNone(recurring.suggested_balance(self.conn, self.isa, "2026-04-10"))
        self.assertIsNone(recurring.suggested_balance(self.conn, self.bank, "2026-04-10"))
        isa.add_contribution(self.conn, self.isa, "2026-02-01", 25_000)
        self.assertEqual(recurring.suggested_balance(self.conn, self.isa, "2026-04-10"),
                         {"suggested_pence": 125_000, "added_pence": 25_000, "since": "2026-01-01"})
        row = next(r for r in checkin.rows(self.conn, "2026-04-10") if r["account_id"] == self.isa)
        self.assertEqual((row["suggested_pence"], row["suggested_added_pence"]), (125_000, 25_000))

    def test_soft_delete_restore_purge(self):
        rule = recurring.create(self.conn, self.isa, 100, 1, "2026-01-01")
        recurring.delete(self.conn, rule)
        self.assertEqual(recurring.list_rules(self.conn), [])
        self.assertEqual(recurring.apply_due(self.conn, "2026-04-10"), 0)
        recurring.restore(self.conn, rule)
        self.assertEqual(recurring.apply_due(self.conn, "2026-04-10"), 4)
        recurring.delete(self.conn, rule, today="2026-01-01")
        self.assertEqual(migrate.purge_deleted(self.conn, "2026-12-19"), 1)
        self.assertEqual(self.paid(), 4)

    def test_bad_input(self):
        for args, extra in (((self.isa, 0, 1, TODAY), {}), ((self.isa, -1, 1, TODAY), {}),
                            ((self.isa, 1, 1, "x"), {}), ((self.isa, 1, 1, TODAY, "2000-01-01"), {}),
                            ((self.isa, 1, 1, TODAY), {"source": "boss"}),
                            ((self.isa, 1, 1, TODAY), {"source": "employer"})):
            with self.subTest(args=args, extra=extra), self.assertRaises(ValueError):
                recurring.create(self.conn, *args, **extra)


class RecurringRouteTests(RecurringCase):
    def call(self, method, path, body=None, query=None):
        return api.dispatch(self.conn, method, path, query or {}, body or {})

    def test_routes(self):
        body = {"account_id": self.isa, "amount": "250", "day_of_month": 1,
                "start_date": TODAY[:8] + "01", "end_date": None}
        status, made = self.call("POST", "/api/recurring", body)
        self.assertEqual(status, 200)
        self.assertEqual(self.paid(), 1)   # recorded straight away
        listed = self.call("GET", "/api/recurring", query={"account_id": str(self.isa)})[1]["rules"]
        self.assertEqual(listed[0]["monthly_pence"], 25_000)
        for bad in (dict(body, amount="x"), dict(body, day_of_month="1"), dict(body, account_id=None),
                    dict(body, start_date="soon")):
            with self.subTest(bad=bad):
                self.assertEqual(self.call("POST", "/api/recurring", bad)[0], 400)
        path = "/api/recurring/%d" % made["id"]
        self.assertEqual(self.call("DELETE", path)[0], 200)
        self.assertEqual(self.call("GET", "/api/deleted")[1]["recurring"][0]["name"], "ISA, £250.00 a month")
        self.assertEqual(self.call("POST", path + "/restore")[0], 200)
        shown = self.call("GET", "/api/accounts/%d/assumptions" % self.isa)[1]
        self.assertEqual((shown["monthly_contribution_pence"], shown["projected_monthly_pence"]), (0, 25_000))
        entry = self.call("GET", "/api/portfolio")[1]["assumptions"]
        self.assertEqual(next(a for a in entry if a["account_id"] == self.isa)["projected_monthly_pence"], 25_000)
        rows = self.call("GET", "/api/checkin")[1]["rows"]
        self.assertIsNotNone(next(r for r in rows if r["account_id"] == self.isa)["suggested_pence"])


if __name__ == "__main__":
    unittest.main()
