import datetime
import unittest

from base import DbCase
from finance import accounts, api, csvio, holdings, migrate, money

TODAY = datetime.date.today().isoformat()


class UnitPriceTests(unittest.TestCase):
    def test_prices_are_pence_with_fractions(self):
        for text, pence in (("65.432", 6543.2), ("£0.0123", 1.23), ("1,234", 123400.0), ("0", 0.0),
                            ("1.5k", 150000.0)):
            with self.subTest(text=text):
                self.assertEqual(money.parse_unit_price(text), pence)
        for bad in ("-1", "abc", "", "1.2.3", 5, "1e3", "nan", "1000000000000"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                money.parse_unit_price(bad)


class HoldingCase(DbCase):
    def setUp(self):
        super().setUp()
        self.isa = accounts.create_account(self.conn, "ISA", "stocks_isa")
        self.gold = holdings.create(self.conn, self.isa, "Gold", "gold", 10, 50_000, "grams")

    def one(self, holding_id=None):
        rows = holdings.list_for_account(self.conn, self.isa)
        return next(h for h in rows if h["id"] == (holding_id or self.gold))

    def balance(self):
        return accounts.list_accounts(self.conn)[0]["current_pence"]


class HoldingTests(HoldingCase):
    def test_gain(self):
        holdings.set_price(self.conn, self.gold, TODAY, 6000)
        row = self.one()
        self.assertEqual((row["value_pence"], row["gain_pence"], row["gain_percent"]), (60_000, 10_000, 20))
        self.assertEqual((row["units"], row["unit_label"], row["price_pence"]), (10, "grams", 6000))

    def test_no_price_is_worth_nothing_and_not_a_loss(self):
        row = self.one()
        self.assertEqual((row["value_pence"], row["gain_pence"], row["gain_percent"]), (0, None, None))
        self.assertEqual(holdings.summary(self.conn),
                         {"value_pence": 0, "cost_pence": 0, "gain_pence": 0, "unpriced": 1, "holdings": 1})

    def test_selling(self):
        holdings.sell(self.conn, self.gold, 5)
        self.assertEqual((self.one()["units"], self.one()["cost_pence"]), (5, 25_000))
        with self.assertRaises(ValueError):
            holdings.sell(self.conn, self.gold, 11)
        holdings.sell(self.conn, self.gold, 5)
        self.assertEqual((self.one()["units"], self.one()["cost_pence"]), (0, 0))

    def test_selling_tiny_fractions_leaves_no_dust(self):
        small = holdings.create(self.conn, self.isa, "Coin", "other", 0.3, 300)
        for _ in range(3):
            holdings.sell(self.conn, small, 0.1)
        self.assertEqual((self.one(small)["units"], self.one(small)["cost_pence"]), (0, 0))
        tiny = holdings.create(self.conn, self.isa, "Dust", "other", 0.0001, 1)
        self.assertEqual(self.one(tiny)["units"], 0.0001)

    def test_buying_more(self):
        holdings.add_purchase(self.conn, self.gold, 2, 13_000)
        self.assertEqual((self.one()["units"], self.one()["cost_pence"]), (12, 63_000))

    def test_bad_numbers(self):
        for units in (0, -1, float("nan"), float("inf"), 1e13):
            with self.subTest(units=units):
                for action in (lambda: holdings.create(self.conn, self.isa, "X", "fund", units, 1),
                               lambda: holdings.add_purchase(self.conn, self.gold, units, 1),
                               lambda: holdings.sell(self.conn, self.gold, units)):
                    self.assertRaises(ValueError, action)
        for args in (("X", "bond", 1, 1), ("", "fund", 1, 1), ("X", "fund", 1, -1)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                holdings.create(self.conn, self.isa, *args)
        with self.assertRaises(ValueError):
            holdings.set_price(self.conn, self.gold, TODAY, -1)

    def test_only_investment_accounts_hold_things(self):
        bank = accounts.create_account(self.conn, "Bank", "current_savings")
        with self.assertRaises(ValueError):
            holdings.create(self.conn, bank, "X", "fund", 1, 1)
        with self.assertRaises(ValueError):
            accounts.update_account(self.conn, self.isa, type="current_savings")
        accounts.update_account(self.conn, self.isa, type="pension")


class RecordPriceTests(HoldingCase):
    def test_snapshot_is_the_sum_and_history_stays(self):
        accounts.set_balance(self.conn, self.isa, "2026-01-01", 999)
        other = holdings.create(self.conn, self.isa, "Fund", "fund", 3, 0)
        result = holdings.record_prices(self.conn, TODAY, {self.gold: "60", other: "0.335"})
        self.assertEqual(result, {"updated_accounts": [self.isa]})
        self.assertEqual(self.balance(), 60_000 + 101)
        self.assertEqual(accounts.list_snapshots(self.conn, self.isa)[0], {"date": "2026-01-01", "pence": 999})

    def test_one_bad_price_saves_nothing(self):
        other = holdings.create(self.conn, self.isa, "Fund", "fund", 3, 0)
        for bad in ("-1", "abc"):
            with self.subTest(bad=bad):
                with self.assertRaisesRegex(ValueError, "Fund"):
                    holdings.record_prices(self.conn, TODAY, {self.gold: "60", other: bad})
        with self.assertRaises(ValueError):
            holdings.record_prices(self.conn, "2999-01-01", {self.gold: "60"})
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM holding_prices").fetchone()[0], 0)
        self.assertEqual(accounts.list_snapshots(self.conn, self.isa), [])

    def test_backdating_uses_prices_of_that_date(self):
        other = holdings.create(self.conn, self.isa, "Fund", "fund", 1, 0)
        holdings.record_prices(self.conn, "2026-01-01", {self.gold: "10", other: "1"})
        holdings.record_prices(self.conn, TODAY, {self.gold: "60", other: "2"})
        holdings.record_prices(self.conn, "2026-02-01", {other: "3"})
        self.assertEqual(accounts.list_snapshots(self.conn, self.isa)[1], {"date": "2026-02-01", "pence": 10_300})

    def test_changes_to_units_update_todays_balance(self):
        holdings.record_prices(self.conn, TODAY, {self.gold: "60"})
        holdings.sell(self.conn, self.gold, 5)
        self.assertEqual(self.balance(), 30_000)
        holdings.add_purchase(self.conn, self.gold, 1, 6_000)
        self.assertEqual(self.balance(), 36_000)
        holdings.update(self.conn, self.gold, units=2)
        self.assertEqual(self.balance(), 12_000)
        holdings.sell(self.conn, self.gold, 2)
        self.assertEqual(self.balance(), 0)

    def test_unpriced_holdings_never_overwrite_a_typed_balance(self):
        accounts.set_balance(self.conn, self.isa, TODAY, 999)
        holdings.sell(self.conn, self.gold, 1)
        holdings.delete(self.conn, self.gold)
        self.assertEqual(self.balance(), 999)

    def test_delete_restore_purge_reset(self):
        other = holdings.create(self.conn, self.isa, "Fund", "fund", 1, 100)
        holdings.record_prices(self.conn, TODAY, {self.gold: "60", other: "2"})
        holdings.delete(self.conn, self.gold)
        self.assertEqual(self.balance(), 200)
        self.assertEqual([h["id"] for h in holdings.list_for_account(self.conn, self.isa)], [other])
        holdings.restore(self.conn, self.gold)
        self.assertEqual(self.balance(), 60_200)
        holdings.delete(self.conn, self.gold, today="2026-01-01")
        self.assertEqual(migrate.purge_deleted(self.conn, "2026-12-17"), 1)
        accounts.delete_account(self.conn, self.isa, today="2026-01-01")
        self.assertEqual(holdings.summary(self.conn)["holdings"], 0)
        self.assertEqual(migrate.purge_deleted(self.conn, "2026-12-17"), 1)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM holding_prices").fetchone()[0], 0)
        csvio.reset(self.conn)


class HoldingRouteTests(HoldingCase):
    def call(self, method, path, body=None):
        return api.dispatch(self.conn, method, path, {}, body or {})

    def test_routes(self):
        listing = "/api/accounts/%d/holdings" % self.isa
        body = {"name": "Fund", "kind": "fund", "units": "1,000.5", "cost": "200", "unit_label": ""}
        status, made = self.call("POST", listing, body)
        self.assertEqual(status, 200)
        new = "/api/holdings/%d" % made["id"]
        self.assertEqual(self.call("GET", listing)[1]["holdings"][0]["units"], 1000.5)
        for bad in (dict(body, units="x"), dict(body, units=True), dict(body, cost="x")):
            self.assertEqual(self.call("POST", listing, bad)[0], 400)
        self.assertEqual(self.call("PUT", new, {"name": "Renamed", "cost": "300"})[0], 200)
        self.assertEqual(self.call("POST", new + "/purchase", {"units": 1, "cost": "1"})[0], 200)
        self.assertEqual(self.call("POST", new + "/sell", {"units": "1"})[0], 200)
        self.assertEqual(self.call("POST", new + "/sell", {"units": "5000"})[0], 400)
        self.assertEqual(self.call("POST", "/api/holdings/prices",
                                   {"date": TODAY, "prices": {str(made["id"]): "1"}})[0], 200)
        self.assertEqual(self.call("POST", "/api/holdings/prices", {"date": TODAY, "prices": []})[0], 400)
        self.assertEqual(self.call("GET", "/api/holdings/summary")[1]["value_pence"], 100_050)
        self.assertEqual(self.call("DELETE", new)[0], 200)
        self.assertEqual([h["name"] for h in self.call("GET", "/api/deleted")[1]["holdings"]], ["Renamed"])
        self.assertEqual(self.call("POST", new + "/restore")[0], 200)
        self.assertEqual(self.call("DELETE", "/api/holdings/999")[0], 404)
        self.assertTrue(self.call("GET", "/api/accounts")[1]["accounts"][0]["has_holdings"])


if __name__ == "__main__":
    unittest.main()
