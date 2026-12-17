import datetime
import unittest

from base import DbCase
from finance import accounts, api


class AccountTests(DbCase):
    def test_credit_card_is_subtracted(self):
        current = accounts.create_account(self.conn, "Current", "current_savings")
        card = accounts.create_account(self.conn, "Card", "credit_card")
        accounts.set_balance(self.conn, current, "2026-12-01", 200000)
        accounts.set_balance(self.conn, card, "2026-12-01", 50000)
        worth = accounts.net_worth(self.conn)
        self.assertEqual(worth["net_pence"], 150000)
        self.assertEqual(worth["assets_pence"], 200000)
        self.assertEqual(worth["liabilities_pence"], 50000)
        self.assertEqual(worth["by_type"], {"current_savings": 200000, "credit_card": 50000})
        flags = {a["name"]: a["is_liability"] for a in accounts.list_accounts(self.conn)}
        self.assertEqual(flags, {"Current": False, "Card": True})

    def test_same_date_replaces(self):
        a = accounts.create_account(self.conn, "A", "current_savings")
        accounts.set_balance(self.conn, a, "2026-12-01", 100)
        accounts.set_balance(self.conn, a, "2026-12-01", 250)
        self.assertEqual(accounts.list_accounts(self.conn)[0]["current_pence"], 250)
        self.assertEqual(len(accounts.list_snapshots(self.conn, a)), 1)

    def test_current_is_latest_by_date_not_insertion(self):
        a = accounts.create_account(self.conn, "A", "current_savings")
        accounts.set_balance(self.conn, a, "2026-12-10", 900)
        accounts.set_balance(self.conn, a, "2026-01-01", 100)
        self.assertEqual(accounts.list_accounts(self.conn)[0]["current_pence"], 900)

    def test_empty_database(self):
        worth = accounts.net_worth(self.conn)
        self.assertEqual((worth["assets_pence"], worth["liabilities_pence"], worth["net_pence"]), (0, 0, 0))
        self.assertEqual(accounts.net_worth_history(self.conn), [])

    def test_history_carries_balances_forward(self):
        a = accounts.create_account(self.conn, "A", "current_savings")
        card = accounts.create_account(self.conn, "C", "credit_card")
        accounts.set_balance(self.conn, a, "2026-01-01", 1000)
        accounts.set_balance(self.conn, card, "2026-02-01", 300)
        accounts.set_balance(self.conn, a, "2026-03-01", 2000)
        self.assertEqual(accounts.net_worth_history(self.conn), [
            {"date": "2026-01-01", "net_pence": 1000},
            {"date": "2026-02-01", "net_pence": 700},
            {"date": "2026-03-01", "net_pence": 1700},
        ])

    def test_future_balance_is_refused(self):
        a = accounts.create_account(self.conn, "A", "current_savings")
        today = datetime.date.today()
        accounts.set_balance(self.conn, a, today.isoformat(), 1)
        with self.assertRaisesRegex(ValueError, "future"):
            accounts.set_balance(self.conn, a, (today + datetime.timedelta(days=1)).isoformat(), 2)

    def test_rejects_bad_values(self):
        with self.assertRaises(ValueError):
            accounts.create_account(self.conn, "X", "crypto")
        with self.assertRaises(ValueError):
            accounts.create_account(self.conn, "  ", "pension")
        a = accounts.create_account(self.conn, "A", "pension")
        for bad in ["01/12/2026", "2026-13-01", "20261201", "", None]:
            with self.subTest(date=bad), self.assertRaises(ValueError):
                accounts.set_balance(self.conn, a, bad, 1)
        with self.assertRaises(LookupError):
            accounts.set_balance(self.conn, 999, "2026-12-01", 1)


class AccountRouteTests(DbCase):
    def call(self, method, path, body=None):
        return api.dispatch(self.conn, method, path, {}, body or {})

    def test_lifecycle(self):
        status, made = self.call("POST", "/api/accounts", {"name": "A", "type": "pension", "provider": "P"})
        self.assertEqual(status, 200)
        base = "/api/accounts/%d" % made["id"]
        self.assertEqual(self.call("POST", base + "/snapshots",
                                   {"date": "2026-12-01", "amount": "£1,234.5"})[0], 200)
        self.assertEqual(self.call("GET", base + "/snapshots")[1]["snapshots"],
                         [{"date": "2026-12-01", "pence": 123450}])
        status, error = self.call("POST", base + "/snapshots", {"date": "2026-12-01", "amount": "abc"})
        self.assertEqual((status, error["error"]), (400, "Enter an amount like 1234.50"))
        self.assertEqual(self.call("PUT", base, {"name": "B", "type": "stock_plan"})[0], 200)
        listed = self.call("GET", "/api/accounts")[1]["accounts"]
        self.assertEqual((listed[0]["name"], listed[0]["type"], listed[0]["provider"]), ("B", "stock_plan", "P"))
        self.assertEqual(self.call("GET", "/api/networth")[1]["history"][0]["net_pence"], 123450)
        self.assertEqual(self.call("DELETE", base)[0], 200)
        self.assertEqual(self.call("GET", "/api/networth")[1]["net_pence"], 0)
        self.assertEqual(self.call("DELETE", base)[0], 404)

    def test_non_text_name_is_400(self):
        self.assertEqual(self.call("POST", "/api/accounts", {"name": 5, "type": "pension"})[0], 400)
        self.assertEqual(self.call("POST", "/api/accounts", {"name": "A", "type": ["x"]})[0], 400)


if __name__ == "__main__":
    unittest.main()
