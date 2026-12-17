import unittest

from base import DbCase
from finance import accounts, api, checkin

TODAY = "2026-12-17"


class CheckinTests(DbCase):
    def setUp(self):
        super().setUp()
        self.bank = accounts.create_account(self.conn, "Bank", "current_savings")
        self.card = accounts.create_account(self.conn, "Card", "credit_card")

    def count(self):
        return self.conn.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0]

    def test_rows_without_history_and_ordering(self):
        second = accounts.create_account(self.conn, "apple", "current_savings")
        accounts.set_balance(self.conn, self.card, "2026-12-01", 500)
        rows = checkin.rows(self.conn, TODAY)
        self.assertEqual([r["account_id"] for r in rows], [second, self.bank, self.card])
        self.assertEqual((rows[0]["last_pence"], rows[0]["last_date"]), (None, None))
        self.assertEqual((rows[2]["last_pence"], rows[2]["last_date"], rows[2]["is_liability"]),
                         (500, "2026-12-01", True))

    def test_blank_is_skipped(self):
        result = checkin.save(self.conn, TODAY, {self.bank: "1,000", self.card: "  "})
        self.assertEqual(result, {"saved": 1, "net_pence": 100000, "change_pence": None})
        self.assertEqual(self.count(), 1)

    def test_one_bad_entry_saves_nothing(self):
        with self.assertRaises(checkin.CheckinError) as raised:
            checkin.save(self.conn, TODAY, {self.bank: "5", self.card: "abc"})
        self.assertEqual(list(raised.exception.errors), [self.card])
        self.assertEqual(self.count(), 0)

    def test_replaces_same_date_and_reports_change(self):
        checkin.save(self.conn, TODAY, {self.bank: "1000"})
        result = checkin.save(self.conn, TODAY, {self.bank: "1200", self.card: "£500"})
        self.assertEqual((result["net_pence"], result["change_pence"]), (70000, -30000))
        self.assertEqual(self.count(), 2)

    def test_unknown_or_deleted_account_saves_nothing(self):
        accounts.delete_account(self.conn, self.card)
        for bad in (self.card, 999):
            with self.subTest(bad=bad), self.assertRaises(checkin.CheckinError):
                checkin.save(self.conn, TODAY, {self.bank: "1", bad: "2"})
        self.assertEqual(self.count(), 0)

    def test_days_since_update(self):
        self.assertIsNone(checkin.days_since_update(self.conn, TODAY))
        accounts.set_balance(self.conn, self.bank, "2026-11-17", 1)
        self.assertEqual(checkin.days_since_update(self.conn, TODAY), 30)
        accounts.delete_account(self.conn, self.bank)
        self.assertIsNone(checkin.days_since_update(self.conn, TODAY))

    def test_routes(self):
        def call(method, body=None):
            return api.dispatch(self.conn, method, "/api/checkin", {}, body or {})

        status, body = call("GET")
        self.assertEqual((status, len(body["rows"]), body["days_since_update"]), (200, 2, None))
        status, body = call("POST", {"date": "2026-12-01", "balances": {str(self.bank): "1,200.50"}})
        self.assertEqual((status, body["saved"], body["net_pence"]), (200, 1, 120050))
        status, body = call("POST", {"date": "2026-12-01",
                                     "balances": {str(self.bank): "1", str(self.card): "abc"}})
        self.assertEqual(status, 400)
        self.assertEqual(body["fields"], {str(self.card): "Enter an amount like 1234.50"})
        self.assertIn("Card", body["error"])
        for bad in ({"balances": {}}, {"date": "2999-01-01", "balances": {}},
                    {"date": "2026-12-01", "balances": []},
                    {"date": "2026-12-01", "balances": {"x": "1"}},
                    {"date": "2026-12-01", "balances": {str(self.bank): 5}}):
            with self.subTest(bad=bad):
                self.assertEqual(call("POST", bad)[0], 400)


if __name__ == "__main__":
    unittest.main()
