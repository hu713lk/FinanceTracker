import datetime
import unittest

from base import DbCase
from finance import accounts, allocation, api, csvio, holdings

TODAY = datetime.date.today().isoformat()


class AllocationCase(DbCase):
    def add(self, name, kind, pence):
        return accounts.create_account(self.conn, name, kind, opening_pence=pence, date=TODAY)

    def classes(self):
        return {c["class"]: c["pence"] for c in allocation.summarise(self.conn)["classes"]}


class SummaryTests(AllocationCase):
    def test_accounts_and_holdings_by_class(self):
        self.add("Bank", "current_savings", 100_000)
        isa = self.add("ISA", "stocks_isa", None)
        fund = holdings.create(self.conn, isa, "F", "fund", 6, 0)
        gold = holdings.create(self.conn, isa, "G", "gold", 4, 0)
        holdings.record_prices(self.conn, TODAY, {fund: "100", gold: "100"})
        self.add("Work", "pension", 200_000)
        self.add("Home", "property", 1_000_000)
        self.add("Mortgage", "mortgage", 500_000)
        result = allocation.summarise(self.conn)
        self.assertEqual(self.classes(), {"Cash": 100_000, "Investments": 60_000, "Pension": 200_000,
                                          "Property": 1_000_000, "Gold & other": 40_000})
        self.assertEqual([c["class"] for c in result["classes"]], allocation.CLASSES)
        self.assertEqual((result["total_pence"], result["debt_pence"]), (1_400_000, 500_000))
        self.assertEqual(round(sum(c["percent"] for c in result["classes"]), 1), 100.0)

    def test_kinds_inside_a_pension(self):
        work = self.add("Work", "pension", None)
        ids = [holdings.create(self.conn, work, k, k, 1, 0) for k in ("fund", "share", "cash", "other")]
        holdings.record_prices(self.conn, TODAY, {i: "1" for i in ids})
        self.assertEqual(self.classes(), {"Pension": 200, "Cash": 100, "Gold & other": 100})

    def test_thirds_still_total_100(self):
        for name, kind in (("a", "current_savings"), ("b", "pension"), ("c", "property")):
            self.add(name, kind, 100)
        percents = [c["percent"] for c in allocation.summarise(self.conn)["classes"]]
        self.assertEqual(round(sum(percents), 1), 100.0)

    def test_nothing_only_debts_zero_price_and_overdraft(self):
        empty = {"total_pence": 0, "debt_pence": 0, "classes": []}
        self.assertEqual(allocation.summarise(self.conn), empty)
        self.add("Card", "credit_card", 500)
        self.add("Bank", "current_savings", -200)
        self.assertEqual(allocation.summarise(self.conn), dict(empty, debt_pence=700))
        isa = self.add("ISA", "stocks_isa", None)
        dud = holdings.create(self.conn, isa, "Dud", "share", 5, 100)
        holdings.record_prices(self.conn, TODAY, {dud: "0"})
        self.assertEqual(allocation.summarise(self.conn)["classes"], [])

    def test_unpriced_holdings_keep_the_typed_balance(self):
        isa = self.add("ISA", "stocks_isa", 5_000)
        holdings.create(self.conn, isa, "New", "gold", 1, 1)
        self.assertEqual(self.classes(), {"Investments": 5_000})


class TargetTests(AllocationCase):
    def test_compare(self):
        self.assertIsNone(allocation.get_target(self.conn))
        self.assertEqual(allocation.compare(self.conn), [])
        self.add("Bank", "current_savings", 150_000)
        self.add("Work", "pension", 50_000)
        allocation.set_target(self.conn, {"Cash": 50, "Investments": 50})
        rows = {r["class"]: r for r in allocation.compare(self.conn)}
        self.assertEqual(rows["Cash"], {"class": "Cash", "percent": 75.0, "target_percent": 50,
                                        "diff_pence": 50_000})
        self.assertEqual((rows["Investments"]["diff_pence"], rows["Pension"]["diff_pence"]), (-100_000, 50_000))
        self.assertNotIn("Property", rows)

    def test_bad_targets(self):
        for bad in ({"Cash": 60, "Pension": 20}, {"Cars": 100}, {"Cash": -1, "Pension": 101},
                    {"Cash": float("nan")}, {"Cash": "100"}, {}, []):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                allocation.set_target(self.conn, bad)

    def test_routes_and_reset(self):
        def call(method, path, body=None):
            return api.dispatch(self.conn, method, path, {}, body or {})

        self.assertEqual(call("PUT", "/api/allocation/target", {"target": {"Cash": 100}})[0], 200)
        body = call("GET", "/api/allocation")[1]
        self.assertEqual((body["target"], body["classes"]), ({"Cash": 100}, []))
        self.assertEqual(call("PUT", "/api/allocation/target", {"target": {"Cash": 1}})[0], 400)
        self.assertEqual(call("PUT", "/api/allocation/target", {})[0], 400)
        csvio.reset(self.conn)
        self.assertIsNone(allocation.get_target(self.conn))
        allocation.set_target(self.conn, {"Cash": 100})
        self.assertEqual(call("PUT", "/api/allocation/target", {"target": None})[0], 200)
        self.assertIsNone(allocation.get_target(self.conn))


if __name__ == "__main__":
    unittest.main()
