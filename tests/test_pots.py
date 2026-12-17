import unittest

from base import DbCase
from finance import accounts, api, pots

TODAY = "2026-12-17"


class MonthlyNeededTests(unittest.TestCase):
    def test_twelve_months(self):
        self.assertEqual(pots.monthly_needed(120000, 0, TODAY, "2027-12-17"), 10000)

    def test_part_month_is_not_counted_and_rounds_up(self):
        self.assertEqual(pots.monthly_needed(1000, 0, TODAY, "2027-03-16"), 500)
        self.assertEqual(pots.monthly_needed(1000, 0, TODAY, "2027-03-17"), 334)

    def test_past_date_needs_full_remaining(self):
        self.assertEqual(pots.monthly_needed(5000, 1000, TODAY, "2020-01-01"), 4000)

    def test_reached_target(self):
        self.assertEqual(pots.monthly_needed(100, 200, TODAY, "2027-01-01"), 0)


class PotTests(DbCase):
    def test_withdraw_floor_and_percent_cap(self):
        pot = pots.create_pot(self.conn, "Holiday", 1000, "2027-06-01")
        pots.add_to_pot(self.conn, pot, 500)
        pots.add_to_pot(self.conn, pot, -900)
        self.assertEqual(pots.list_pots(self.conn, TODAY)[0]["saved_pence"], 0)
        pots.add_to_pot(self.conn, pot, 5000)
        listed = pots.list_pots(self.conn, TODAY)[0]
        self.assertEqual((listed["percent"], listed["monthly_needed_pence"]), (100, 0))

    def test_empty(self):
        self.assertEqual(pots.list_pots(self.conn, TODAY), [])

    def test_validation(self):
        for name, target, date in [("", 1, TODAY), ("A", 0, TODAY), ("A", -5, TODAY), ("A", 1, "soon")]:
            with self.subTest(name=name, target=target, date=date), self.assertRaises(ValueError):
                pots.create_pot(self.conn, name, target, date)
        with self.assertRaises(LookupError):
            pots.create_pot(self.conn, "A", 1, TODAY, account_id=99)

    def test_deleting_account_keeps_pot(self):
        account = accounts.create_account(self.conn, "A", "current_savings")
        pots.create_pot(self.conn, "P", 100, TODAY, account)
        accounts.delete_account(self.conn, account)
        self.assertIsNone(pots.list_pots(self.conn, TODAY)[0]["account_id"])

    def test_routes(self):
        def call(method, path, body=None):
            return api.dispatch(self.conn, method, path, {}, body or {})

        status, made = call("POST", "/api/pots",
                            {"name": "P", "target": "1200", "target_date": "2030-01-01", "account_id": ""})
        self.assertEqual(status, 200)
        base = "/api/pots/%d" % made["id"]
        self.assertEqual(call("POST", base + "/add", {"amount": "£50"})[0], 200)
        self.assertEqual(call("PUT", base, {"name": "Q", "target": "100"})[0], 200)
        pot = call("GET", "/api/pots")[1]["pots"][0]
        self.assertEqual((pot["name"], pot["target_pence"], pot["saved_pence"], pot["percent"]),
                         ("Q", 10000, 5000, 50))
        self.assertEqual(call("PUT", base, {"account_id": "x"})[0], 400)
        self.assertEqual(call("DELETE", base)[0], 200)
        self.assertEqual(call("POST", base + "/add", {"amount": "1"})[0], 404)


if __name__ == "__main__":
    unittest.main()
