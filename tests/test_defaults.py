import datetime
import unittest

from base import DbCase
from finance import accounts, api, defaults


class DefaultTests(DbCase):
    def call(self, method, path, body=None):
        return api.dispatch(self.conn, method, path, {}, body or {})

    def create(self, **extra):
        return self.call("POST", "/api/accounts", dict({"name": "A", "type": "pension"}, **extra))

    def test_every_type_has_a_rate(self):
        self.assertEqual(sorted(defaults.DEFAULT_RATES), sorted(accounts.TYPES))
        self.create()
        self.assertEqual(self.call("GET", "/api/accounts")[1]["accounts"][0]["default_rate"], 0.05)

    def test_pot_presets(self):
        self.assertEqual(self.call("GET", "/api/presets"),
                         (200, {"pots": ["Holiday", "Emergency fund", "Clothes", "Car", "Home"]}))

    def test_opening_balance_defaults_to_today(self):
        self.assertEqual(self.create(opening_balance="2.5k")[0], 200)
        self.assertEqual(accounts.list_accounts(self.conn)[0]["current_pence"], 250000)
        account = accounts.list_accounts(self.conn)[0]["id"]
        self.assertEqual(accounts.list_snapshots(self.conn, account)[0]["date"],
                         datetime.date.today().isoformat())

    def test_opening_balance_with_a_date(self):
        self.create(opening_balance="1", date="2026-01-02")
        self.assertEqual(accounts.net_worth_history(self.conn), [{"date": "2026-01-02", "net_pence": 100}])

    def test_blank_opening_balance_records_nothing(self):
        self.assertEqual(self.create(opening_balance="  ")[0], 200)
        self.assertEqual(accounts.net_worth_history(self.conn), [])

    def test_bad_opening_balance_creates_no_account(self):
        for extra in ({"opening_balance": "abc"}, {"opening_balance": 5},
                      {"opening_balance": "1", "date": "2999-01-01"},
                      {"opening_balance": "1", "date": "soon"}):
            with self.subTest(extra=extra):
                self.assertEqual(self.create(**extra)[0], 400)
        self.assertEqual(accounts.list_accounts(self.conn), [])


if __name__ == "__main__":
    unittest.main()
