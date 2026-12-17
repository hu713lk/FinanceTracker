import unittest

from base import DbCase
from finance import accounts, api, checkin, holdings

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
        self.assertEqual(result, {"saved": 1, "net_pence": 100000, "change_pence": None, "gain_pence": 0})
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


class CheckinHoldingTests(DbCase):
    def setUp(self):
        super().setUp()
        self.bank = accounts.create_account(self.conn, "Bank", "current_savings")
        self.isa = accounts.create_account(self.conn, "ISA", "stocks_isa")
        self.gold = holdings.create(self.conn, self.isa, "Gold", "gold", 10, 50_000)
        self.fund = holdings.create(self.conn, self.isa, "Fund", "fund", 2, 1_000)
        holdings.record_prices(self.conn, "2026-11-01", {self.gold: "50", self.fund: "5"})

    def stored(self):
        return [tuple(r) for table in ("snapshots", "holding_prices")
                for r in self.conn.execute("SELECT * FROM %s ORDER BY 1, 2" % table)]

    def test_rows_include_holdings_with_last_prices(self):
        rows = {r["account_id"]: r for r in checkin.rows(self.conn, TODAY)}
        self.assertEqual((rows[self.bank]["has_holdings"], rows[self.bank]["holdings"]), (False, []))
        self.assertTrue(rows[self.isa]["has_holdings"])
        self.assertEqual([(h["name"], h["price_pence"]) for h in rows[self.isa]["holdings"]],
                         [("Fund", 500), ("Gold", 5000)])

    def test_prices_and_balances_save_together(self):
        result = checkin.save(self.conn, TODAY, {self.bank: "100"}, {self.gold: "60", self.fund: ""})
        self.assertEqual(result["saved"], 2)
        self.assertEqual(result["net_pence"], 10_000 + 60_000 + 1_000)
        self.assertEqual(result["change_pence"], 20_000)
        self.assertEqual(result["gain_pence"], 10_000 + 0)

    def test_a_typed_balance_for_a_holdings_account_saves_nothing(self):
        before = self.stored()
        with self.assertRaises(checkin.CheckinError) as raised:
            checkin.save(self.conn, TODAY, {self.bank: "1", self.isa: "5"}, {self.gold: "60"})
        self.assertEqual(raised.exception.errors, {self.isa: "Update the prices instead"})
        self.assertIn("ISA", str(raised.exception))
        self.assertEqual(self.stored(), before)

    def test_one_bad_price_fails_the_whole_save(self):
        before = self.stored()
        with self.assertRaises(checkin.CheckinError) as raised:
            checkin.save(self.conn, TODAY, {self.bank: "1"}, {self.gold: "60", self.fund: "abc"})
        self.assertEqual(list(raised.exception.price_errors), [self.fund])
        self.assertIn("Fund", str(raised.exception))
        self.assertEqual(self.stored(), before)

    def test_route(self):
        def post(body):
            return api.dispatch(self.conn, "POST", "/api/checkin", {}, dict(body, date=TODAY))

        status, body = post({"balances": {}, "prices": {str(self.gold): "x"}})
        self.assertEqual((status, list(body["price_fields"])), (400, [str(self.gold)]))
        self.assertEqual(post({"balances": {}, "prices": []})[0], 400)
        self.assertEqual(post({"balances": {}, "prices": {str(self.gold): "61"}})[0], 200)


if __name__ == "__main__":
    unittest.main()
