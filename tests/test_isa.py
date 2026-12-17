import datetime
import unittest

from base import DbCase
from finance import accounts, api, isa


class TaxYearTests(unittest.TestCase):
    def test_boundaries(self):
        self.assertEqual(isa.tax_year_label("2026-04-05"), "2025/26")
        self.assertEqual(isa.tax_year_label("2026-04-06"), "2026/27")
        self.assertEqual(isa.tax_year_label("2099-12-31"), "2099/00")


class IsaTests(DbCase):
    def make(self, type="cash_isa", name="ISA"):
        return accounts.create_account(self.conn, name, type)

    def test_total_across_isas(self):
        isa.add_contribution(self.conn, self.make("cash_isa", "C"), "2026-05-01", 500000)
        isa.add_contribution(self.conn, self.make("stocks_isa", "S"), "2026-06-01", 1000000)
        summary = isa.isa_summary(self.conn, "2026/27")
        self.assertEqual(summary["used_pence"], 1500000)
        self.assertEqual(summary["remaining_pence"], 500000)
        self.assertEqual(summary["allowance_pence"], 2000000)
        self.assertFalse(summary["over_allowance"])
        self.assertEqual([(a["name"], a["used_pence"]) for a in summary["by_account"]],
                         [("C", 500000), ("S", 1000000)])

    def test_previous_year_excluded(self):
        a = self.make()
        isa.add_contribution(self.conn, a, "2026-04-05", 100)
        isa.add_contribution(self.conn, a, "2027-04-06", 100)
        isa.add_contribution(self.conn, a, "2027-04-05", 7)
        self.assertEqual(isa.isa_summary(self.conn, "2026/27")["used_pence"], 7)

    def test_over_allowance(self):
        isa.add_contribution(self.conn, self.make("lifetime_isa"), "2026-05-01", 2100000)
        summary = isa.isa_summary(self.conn, "2026/27")
        self.assertTrue(summary["over_allowance"])
        self.assertEqual(summary["remaining_pence"], 0)

    def test_negative_entry_corrects_a_mistake(self):
        a = self.make()
        isa.add_contribution(self.conn, a, "2026-05-01", 1000)
        isa.add_contribution(self.conn, a, "2026-05-02", -1000)
        self.assertEqual(isa.isa_summary(self.conn, "2026/27")["used_pence"], 0)

    def test_rejections(self):
        with self.assertRaises(ValueError):
            isa.add_contribution(self.conn, self.make("pension"), "2026-05-01", 100)
        with self.assertRaises(ValueError):
            isa.add_contribution(self.conn, self.make(), "2026-05-01", 0)
        for bad in ("2026", "2026/28", "abc"):
            with self.subTest(year=bad), self.assertRaises(ValueError):
                isa.isa_summary(self.conn, bad)

    def test_empty(self):
        self.assertEqual(isa.isa_summary(self.conn, "2026/27")["used_pence"], 0)

    def test_routes(self):
        a = self.make()
        today = datetime.date.today().isoformat()
        status, _ = api.dispatch(self.conn, "POST", "/api/accounts/%d/contributions" % a, {},
                                 {"date": today, "amount": "£10"})
        self.assertEqual(status, 200)
        status, summary = api.dispatch(self.conn, "GET", "/api/isa", {}, {})
        self.assertEqual((status, summary["tax_year"], summary["used_pence"]),
                         (200, isa.tax_year_label(today), 1000))


if __name__ == "__main__":
    unittest.main()
