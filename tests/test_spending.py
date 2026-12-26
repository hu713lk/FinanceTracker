import unittest

from base import DbCase
from finance import api, csvio, income, spending

# 1 January to 31 March 2026 is 90 days, or 2.957 average months.
MONTHS = 90 / (365.25 / 12)
BANK = """Date,Description,Amount
01/01/2026,CARD PAYMENT TO TESCO STORES 3021,-100.00
15/01/2026,TESCO STORES 9917,-50.00
20/01/2026,TESCO STORES 9917,20.00
28/01/2026,EMPLOYER LTD SALARY,2500.00
01/02/2026,TRANSFER TO SAVINGS,-500.00
14/02/2026,NETFLIX.COM,-10.99
31/03/2026,ZXQ TRADING,-30.00
"""


class SpendingTests(DbCase):
    def run_it(self, *files, **kwargs):
        return spending.analyse(self.conn, list(files), **kwargs)

    def monthly(self, result):
        return {c["category"]: c["monthly_pence"] for c in result["by_category"]}

    def test_average_by_category(self):
        result = self.run_it(BANK)
        self.assertEqual((result["first"], result["last"], result["transactions"]), ("2026-01-01", "2026-03-31", 7))
        monthly = self.monthly(result)
        self.assertEqual(monthly["Groceries"], round(130_00 / MONTHS))  # the refund comes off
        self.assertEqual(monthly["Fun"], round(10_99 / MONTHS))
        self.assertEqual(monthly["Other"], round(30_00 / MONTHS))
        self.assertAlmostEqual(result["monthly_pence"], 170_99 / MONTHS, delta=2)  # not savings, not salary

    def test_the_same_shop_is_one_payee(self):
        names = [p["name"] for p in self.run_it(BANK)["payees"]]
        self.assertEqual(names.count("tesco stores"), 1)
        self.assertNotIn("employer salary", names)

    def test_overlapping_files_are_not_counted_twice(self):
        self.assertEqual(self.run_it(BANK, BANK)["payees"], self.run_it(BANK)["payees"])
        twice = BANK + "31/03/2026,ZXQ TRADING,-30.00\n"  # two the same day in one file are both real
        self.assertEqual(self.run_it(twice)["transactions"], 8)

    def test_other_layouts(self):
        paid = ("Account name:,Current\n\nDate,Transaction type,Description,Paid out,Paid in,Balance\n"
                "01 Jan 2026,DD,OCTOPUS ENERGY,\"\u00a31,100.50\",,\u00a35\n31 Mar 2026,CR,WAGES,,\u00a32000,\u00a39\n")
        self.assertEqual(self.monthly(self.run_it(paid)), {"Bills": round(1100_50 / MONTHS)})
        card = "Date,Description,Amount\n01/01/2026,PRET A MANGER,4.50\n02/01/2026,ZARA,40\n31/03/2026,PAYMENT RECEIVED,-44.50\n"
        self.assertEqual(set(self.monthly(self.run_it(card))), {"Eating out", "Shopping"})
        bare = "01/01/2026,ALDI,-20\n31/03/2026,ALDI,-25\n"
        self.assertEqual(self.monthly(self.run_it(bare)), {"Groceries": round(45_00 / MONTHS)})
        timed = "Completed Date,Description,Amount\n2026-01-01 10:11:12,Aldi,-20\n2026-03-31T09:00:00Z,Aldi,-25\n"
        self.assertEqual(self.run_it(timed)["last"], "2026-03-31")

    def test_sign_can_be_chosen(self):
        odd = "Date,Description,Amount\n01/01/2026,ALDI,5\n02/02/2026,LIDL,5\n31/03/2026,REFUND,-1\n"
        self.assertEqual(set(self.monthly(self.run_it(odd))), {"Groceries"})
        self.assertNotIn("Groceries", self.monthly(self.run_it(odd, sign="negative")))

    def test_rules_are_kept_and_transactions_are_not(self):
        spending.set_rule(self.conn, "zxq trading", "Home")
        self.assertIn("Home", self.monthly(self.run_it(BANK)))
        kept = " ".join(str(tuple(r)) for r in self.conn.execute("SELECT * FROM settings")).lower()
        self.assertNotIn("tesco", kept)
        csvio.reset(self.conn)
        self.assertNotIn("Home", self.monthly(self.run_it(BANK)))

    def test_bad_files(self):
        for bad in ("", "hello", "Date,Balance\n01/01/2026,5\n", None, "Date,Description,Amount\n",
                    "Date,Description,Amount\n01/01/2026,A,-1\n05/01/2026,A,-1\n"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.run_it(bad)
        self.assertEqual(self.run_it(BANK + "pending,THING,-4\n01/02/2026,THING,abc\n")["unread"], 2)
        for call in (lambda: spending.set_rule(self.conn, "x", "Nope"), lambda: spending.set_rule(self.conn, "", "Other"),
                     lambda: spending.analyse(self.conn, [])):
            with self.assertRaises(ValueError):
                call()

    def test_routes(self):
        def call(method, path, **body):
            return api.dispatch(self.conn, method, path, {}, body)
        self.assertEqual(call("POST", "/api/spending", files=[BANK])[0], 200)
        self.assertEqual(call("PUT", "/api/spending/rule", name="zxq trading", category="Home")[0], 200)
        self.assertEqual(call("PUT", "/api/income/spending", spending="1500")[0], 400)
        income.set_plan(self.conn, 30_000_00, pension_percent=4)
        self.assertEqual(call("PUT", "/api/income/spending", spending="1500")[0], 200)
        plan = income.get_plan(self.conn)
        self.assertEqual((plan["spending_monthly_pence"], plan["pension_percent"]), (1_500_00, 4))


if __name__ == "__main__":
    unittest.main()
