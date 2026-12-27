import unittest

from base import DbCase
from finance import accounts, api, assumptions, csvio, db, migrate, pension, portfolio


class UpgradeTests(unittest.TestCase):
    def test_version_3_upgrades_to_4_keeping_rows_and_twice_harmlessly(self):
        conn = db.connect(":memory:")
        self.addCleanup(conn.close)
        conn.executescript(db._SCHEMA)
        for version in (1, 2, 3):
            for statement in migrate._STEPS[version]:
                conn.execute(statement)
        conn.executescript("""
            PRAGMA user_version = 3;
            INSERT INTO accounts (id, name, type) VALUES (1, 'ISA', 'stocks_isa');
            INSERT INTO contributions (account_id, date, pence) VALUES (1, '2026-05-01', 100);
            INSERT INTO holdings (account_id, name, kind, units) VALUES (1, 'F', 'fund', 2);
            INSERT INTO holding_prices VALUES (1, '2026-05-01', 10);
        """)
        db.init(conn)
        db.init(conn)
        self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], migrate.VERSION)
        self.assertEqual([tuple(r) for r in conn.execute("SELECT account_id, date, pence, source FROM contributions")],
                         [(1, "2026-05-01", 100, "employee")])
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM holding_prices").fetchone()[0], 1)
        for table in ("pension_terms", "recurring", "notes"):
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM %s" % table).fetchone()[0], 0)


class PensionTests(DbCase):
    def setUp(self):
        super().setUp()
        self.pension = accounts.create_account(self.conn, "Work", "pension", opening_pence=0, date="2026-12-01")
        self.bank = accounts.create_account(self.conn, "Bank", "current_savings")

    def call(self, method, path, body=None, query=None):
        return api.dispatch(self.conn, method, path, query or {}, body or {})

    def test_employer_money_is_projected(self):
        assumptions.set(self.conn, self.pension, 0.0, 0)
        pension.set_employer_contribution(self.conn, self.pension, 20_000)
        self.assertEqual(pension.get_employer_contribution(self.conn, self.pension), 20_000)
        self.assertEqual(assumptions.total_monthly_pence(self.conn, self.pension), 20_000)
        self.assertEqual(portfolio.project_portfolio(self.conn, 1)["end_pence"], 240_000)

    def test_allowance_counts_both_sources_within_the_tax_year(self):
        pension.add_contribution(self.conn, self.pension, "2026-04-05", 999)
        pension.add_contribution(self.conn, self.pension, "2026-04-06", 4_000_000)
        pension.add_contribution(self.conn, self.pension, "2027-04-05", 2_500_000, "employer")
        summary = pension.allowance_summary(self.conn, "2026/27")
        self.assertEqual(summary, {
            "tax_year": "2026/27", "allowance_pence": 6_000_000, "used_pence": 6_500_000,
            "remaining_pence": 0, "over_allowance": True,
            "employee_pence": 4_000_000, "employer_pence": 2_500_000})
        with self.assertRaises(ValueError):
            pension.allowance_summary(self.conn, "2026")

    def test_bad_input(self):
        for action in (lambda: pension.add_contribution(self.conn, self.bank, "2026-05-01", 1),
                       lambda: pension.add_contribution(self.conn, self.pension, "2026-05-01", 1, "boss"),
                       lambda: pension.add_contribution(self.conn, self.pension, "2026-05-01", 0),
                       lambda: pension.add_contribution(self.conn, self.pension, "soon", 1),
                       lambda: pension.set_employer_contribution(self.conn, self.bank, 1),
                       lambda: pension.set_employer_contribution(self.conn, self.pension, -1)):
            self.assertRaises(ValueError, action)

    def test_routes_and_settings(self):
        path = "/api/accounts/%d/pension" % self.pension
        self.assertEqual(self.call("GET", path)[1], {"employer_monthly_pence": 0})
        self.assertEqual(self.call("PUT", path, {"employer_monthly": "200"})[0], 200)
        self.assertEqual(self.call("GET", path)[1], {"employer_monthly_pence": 20_000})
        self.assertEqual(self.call("PUT", path, {"employer_monthly": "x"})[0], 400)
        add = "/api/accounts/%d/pension-contributions" % self.pension
        self.assertEqual(self.call("POST", add, {"date": "2026-05-01", "amount": "100", "source": "employer"})[0], 200)
        self.assertEqual(self.call("POST", add, {"date": "2026-05-01", "amount": "100", "source": "x"})[0], 400)
        for bad in ("abc", "-1", 5):
            self.assertEqual(self.call("PUT", "/api/settings", {"pension_annual_allowance": bad})[0], 400)
        self.assertEqual(self.call("PUT", "/api/settings", {"pension_annual_allowance": "10k"})[0], 200)
        status, body = self.call("GET", "/api/pension", query={"tax_year": "2026/27"})
        self.assertEqual((body["allowance_pence"], body["used_pence"], body["employer_pence"]),
                         (1_000_000, 10_000, 10_000))
        self.assertEqual(self.call("GET", "/api/pension")[0], 200)

    def test_purge_and_reset(self):
        pension.set_employer_contribution(self.conn, self.pension, 1)
        accounts.delete_account(self.conn, self.pension, today="2026-01-01")
        self.assertEqual(migrate.purge_deleted(self.conn, "2026-12-19"), 1)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM pension_terms").fetchone()[0], 0)
        self.conn.execute("INSERT INTO notes (text, created_at) VALUES ('x', '2026-01-01')")
        csvio.reset(self.conn)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM notes").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
