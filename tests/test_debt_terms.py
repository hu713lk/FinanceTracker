import unittest

from base import DbCase
from finance import accounts, api, csvio, db, debt, migrate

DAY = "2026-12-01"


class UpgradeTests(unittest.TestCase):
    def test_version_2_upgrades_to_3_with_rows_intact_and_twice_harmlessly(self):
        conn = db.connect(":memory:")
        self.addCleanup(conn.close)
        conn.executescript(db._SCHEMA)
        for version in (1, 2):
            for statement in migrate._STEPS[version]:
                conn.execute(statement)
        conn.executescript("""
            PRAGMA user_version = 2;
            INSERT INTO accounts (id, name, type) VALUES (1, 'ISA', 'cash_isa');
            INSERT INTO snapshots (account_id, date, pence) VALUES (1, '2026-01-01', 500);
            INSERT INTO targets (name, amount_pence, target_date) VALUES ('T', 9, '2030-01-01');
        """)
        before = [line for line in conn.iterdump() if line.startswith("INSERT")]
        db.init(conn)
        db.init(conn)
        self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], migrate.VERSION)
        self.assertEqual([line for line in conn.iterdump() if line.startswith("INSERT")], before)
        for table in ("debt_terms", "holdings", "holding_prices", "property_links"):
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM %s" % table).fetchone()[0], 0)


class DebtCase(DbCase):
    def make(self, name, kind, pence):
        return accounts.create_account(self.conn, name, kind, opening_pence=pence, date=DAY)

    def listed(self, account_id):
        return next(a for a in accounts.list_accounts(self.conn) if a["id"] == account_id)


class TermsAndEquityTests(DebtCase):
    def setUp(self):
        super().setUp()
        self.mortgage = self.make("Mortgage", "mortgage", 15_000_000)
        self.home = self.make("Home", "property", 20_000_000)

    def test_new_types_count_on_the_right_side(self):
        self.make("Car", "loan", 100_000)
        worth = accounts.net_worth(self.conn)
        self.assertEqual((worth["assets_pence"], worth["liabilities_pence"], worth["net_pence"]),
                         (20_000_000, 15_100_000, 4_900_000))
        self.assertEqual(accounts.net_worth_history(self.conn)[-1]["net_pence"], 4_900_000)
        self.assertTrue(self.listed(self.mortgage)["is_liability"])
        self.assertFalse(self.listed(self.home)["is_liability"])
        self.assertEqual(self.listed(self.home)["default_rate"], 0.03)

    def test_equity_follows_the_linked_mortgage(self):
        self.assertIsNone(accounts.equity(self.conn, self.home))
        accounts.link_mortgage(self.conn, self.home, self.mortgage)
        expected = {"value_pence": 20_000_000, "mortgage_pence": 15_000_000, "equity_pence": 5_000_000}
        self.assertEqual(accounts.equity(self.conn, self.home), expected)
        self.assertEqual(self.listed(self.home)["equity"], expected)
        accounts.delete_account(self.conn, self.mortgage)
        self.assertIsNone(accounts.equity(self.conn, self.home))
        accounts.restore_account(self.conn, self.mortgage)
        self.assertEqual(accounts.equity(self.conn, self.home), expected)
        accounts.link_mortgage(self.conn, self.home, None)
        self.assertIsNone(accounts.equity(self.conn, self.home))

    def test_only_a_property_links_to_only_a_mortgage(self):
        loan = self.make("Loan", "loan", 1)
        with self.assertRaises(ValueError):
            accounts.link_mortgage(self.conn, self.home, loan)
        with self.assertRaises(ValueError):
            accounts.link_mortgage(self.conn, loan, self.mortgage)

    def test_terms_and_utilisation(self):
        card = self.make("Card", "credit_card", 150_000)
        self.assertIsNone(debt.get_terms(self.conn, card))
        self.assertIsNone(debt.utilisation(self.conn, card))
        debt.set_terms(self.conn, card, 0.229, 15_000)
        self.assertIsNone(debt.utilisation(self.conn, card))
        debt.set_terms(self.conn, card, 0.229, 15_000, credit_limit_pence=300_000)
        self.assertEqual(debt.utilisation(self.conn, card), 0.5)
        self.assertEqual(debt.get_terms(self.conn, card), {
            "apr": 0.229, "monthly_payment_pence": 15_000,
            "credit_limit_pence": 300_000, "term_months": None, "due_day": None})
        self.assertEqual(self.listed(card)["utilisation"], 0.5)

    def test_bad_terms(self):
        bank = self.make("Bank", "current_savings", 1)
        for args in ((bank, 0.1, 100), (self.mortgage, 1.5, 100), (self.mortgage, -0.1, 100),
                     (self.mortgage, float("nan"), 100), (self.mortgage, 0.1, -1),
                     (self.mortgage, 0.1, 1, -5), (self.mortgage, 0.1, 1, None, 0)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                debt.set_terms(self.conn, *args)

    def test_purge_and_reset_take_terms_and_links_too(self):
        debt.set_terms(self.conn, self.mortgage, 0.05, 90_000)
        accounts.link_mortgage(self.conn, self.home, self.mortgage)
        accounts.delete_account(self.conn, self.mortgage, today="2026-01-01")
        self.assertEqual(migrate.purge_deleted(self.conn, "2026-12-17"), 1)
        for table in ("debt_terms", "property_links"):
            self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM %s" % table).fetchone()[0], 0)
        debt.set_terms(self.conn, self.make("L", "loan", 1), 0.05, 1)
        csvio.reset(self.conn)
        self.assertEqual(accounts.list_accounts(self.conn), [])


class TermsRouteTests(DebtCase):
    def call(self, method, path, body=None):
        return api.dispatch(self.conn, method, path, {}, body or {})

    def test_routes(self):
        card = self.make("Card", "credit_card", 150_000)
        home = self.make("Home", "property", 20_000_000)
        mortgage = self.make("M", "mortgage", 1_000_000)
        path = "/api/accounts/%d/terms" % card
        self.assertEqual(self.call("GET", path), (200, {"terms": None}))
        body = {"apr": 22.9, "monthly_payment": "150", "credit_limit": "3000", "term_months": None}
        self.assertEqual(self.call("PUT", path, body)[0], 200)
        terms = {"apr": 22.9, "monthly_payment_pence": 15_000, "credit_limit_pence": 300_000,
                 "term_months": None, "due_day": None}
        self.assertEqual(self.call("GET", path)[1], {"terms": terms})
        listed = {a["id"]: a for a in self.call("GET", "/api/accounts")[1]["accounts"]}
        self.assertEqual((listed[card]["terms"], listed[card]["utilisation"]), (terms, 0.5))
        for bad in ({}, dict(body, apr="22"), dict(body, monthly_payment="x"),
                    dict(body, term_months=1.5), dict(body, term_months="12")):
            with self.subTest(bad=bad):
                self.assertEqual(self.call("PUT", path, bad)[0], 400)
        link = "/api/accounts/%d/link-mortgage" % home
        self.assertEqual(self.call("PUT", link, {"mortgage_id": mortgage})[0], 200)
        self.assertEqual(self.call("GET", link), (200, {"mortgage_id": mortgage}))
        self.assertEqual(self.call("PUT", link, {"mortgage_id": card})[0], 400)
        self.assertEqual(self.call("PUT", link, {"mortgage_id": 999})[0], 404)


if __name__ == "__main__":
    unittest.main()
