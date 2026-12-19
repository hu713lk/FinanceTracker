import os
import tempfile
import unittest

from base import DbCase
from finance import accounts, api, assumptions, csvio, db, migrate
from finance.projection import project


class UpgradeTests(unittest.TestCase):
    def test_version_one_database_keeps_its_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            conn = db.connect(os.path.join(tmp, "finance.db"))
            try:
                conn.executescript(db._SCHEMA)
                for statement in migrate._STEPS[1]:
                    conn.execute(statement)
                conn.execute("PRAGMA user_version = 1")
                conn.execute("INSERT INTO accounts (id, name, type) VALUES (1, 'A', 'pension')")
                conn.execute("INSERT INTO snapshots (account_id, date, pence) VALUES (1, '2026-01-01', 9)")
                conn.execute("INSERT INTO settings VALUES ('theme', 'light')")
                conn.commit()
                db.init(conn)
                self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], migrate.VERSION)
                self.assertEqual(accounts.list_accounts(conn)[0]["current_pence"], 9)
                before = list(conn.iterdump())
                db.init(conn)
                self.assertEqual(list(conn.iterdump()), before)
                self.assertEqual(api.dispatch(conn, "GET", "/api/settings", {}, {})[1]["theme"], "light")
            finally:
                conn.close()


class AssumptionTests(DbCase):
    def setUp(self):
        super().setUp()
        self.a = accounts.create_account(self.conn, "ISA", "cash_isa")

    def call(self, method, path, body=None):
        return api.dispatch(self.conn, method, path, {}, body or {})

    def test_defaults_then_round_trip(self):
        self.assertEqual(assumptions.get(self.conn, self.a),
                         {"annual_rate": 0.04, "monthly_contribution_pence": 0})
        assumptions.set(self.conn, self.a, 0.07, 100)
        assumptions.set(self.conn, self.a, 0.06, 25000)
        self.assertEqual(assumptions.get(self.conn, self.a),
                         {"annual_rate": 0.06, "monthly_contribution_pence": 25000})

    def test_rejections(self):
        for rate, pence in [(5.0, 0), (-1.0, 0), (float("nan"), 0), (0.05, -1)]:
            with self.subTest(rate=rate, pence=pence), self.assertRaises(ValueError):
                assumptions.set(self.conn, self.a, rate, pence)
        with self.assertRaises(LookupError):
            assumptions.get(self.conn, 999)

    def test_routes_use_percentages(self):
        path = "/api/accounts/%d/assumptions" % self.a
        self.assertEqual(self.call("PUT", path, {"annual_rate": 5, "monthly_contribution": "1k"})[0], 200)
        self.assertEqual(self.call("GET", path),
                         (200, {"annual_rate": 5.0, "monthly_contribution_pence": 100000}))
        for bad in ({"annual_rate": "x", "monthly_contribution": "1"},
                    {"annual_rate": True, "monthly_contribution": "1"},
                    {"annual_rate": 500, "monthly_contribution": "1"}, {"annual_rate": 5}):
            with self.subTest(bad=bad):
                self.assertEqual(self.call("PUT", path, bad)[0], 400)

    def test_purge_and_reset_remove_assumptions(self):
        assumptions.set(self.conn, self.a, 0.05, 1)
        accounts.delete_account(self.conn, self.a, today="2026-01-01")
        self.assertEqual(migrate.purge_deleted(self.conn, "2026-12-17"), 1)
        other = accounts.create_account(self.conn, "B", "pension")
        assumptions.set(self.conn, other, 0.05, 1)
        csvio.reset(self.conn)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM account_assumptions").fetchone()[0], 0)

    def test_settings(self):
        self.assertEqual(self.call("GET", "/api/settings")[1],
                         {"theme": "dark", "inflation": 2.5, "real_terms": False,
                          "pension_annual_allowance_pence": 6_000_000, "sample_mode": False})
        for bad in ({"inflation": 50}, {"inflation": -1}, {"inflation": "3"}, {"inflation": True},
                    {"real_terms": "yes"}, {"theme": "light", "inflation": 99}, {"colour": "x"}):
            with self.subTest(bad=bad):
                self.assertEqual(self.call("PUT", "/api/settings", bad)[0], 400)
        self.assertEqual(self.call("GET", "/api/settings")[1]["theme"], "dark")
        self.assertEqual(self.call("PUT", "/api/settings", {"real_terms": True, "inflation": 3})[0], 200)
        self.assertEqual(self.call("GET", "/api/settings")[1],
                         {"theme": "dark", "inflation": 3.0, "real_terms": True,
                          "pension_annual_allowance_pence": 6_000_000, "sample_mode": False})


class StopContributionTests(unittest.TestCase):
    def test_contributions_stop(self):
        ends = project(100000, 0.0, 10000, 2, stop_contributions_after_month=12)
        self.assertEqual(ends[-1]["balance_pence"], 220000)
        self.assertEqual(project(100, 0.0, 10, 1, stop_contributions_after_month=0)[-1]["balance_pence"], 100)


if __name__ == "__main__":
    unittest.main()
