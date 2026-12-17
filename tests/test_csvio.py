import os
import tempfile
import unittest

from base import DbCase
from finance import accounts, api, csvio, db, pots
from helpers import ServerCase


class ImportTests(DbCase):
    def setUp(self):
        super().setUp()
        self.account = accounts.create_account(self.conn, "Bank, Main", "current_savings")

    def snapshots(self, account=None):
        return [(s["date"], s["pence"])
                for s in accounts.list_snapshots(self.conn, account or self.account)]

    def test_bom_quotes_and_uk_dates(self):
        text = '\ufeffDate,Description,Balance\r\n01/12/2026,"a, b","£1,000.50"\r\n2026-12-02,x,20\r\n\r\n'
        result = csvio.import_balances(self.conn, self.account, text)
        self.assertEqual(result, {"imported": 2, "errors": []})
        self.assertEqual(self.snapshots(), [("2026-12-01", 100050), ("2026-12-02", 2000)])

    def test_bad_rows_reported_by_line(self):
        text = "date,balance\n01/12/2026,abc\n02/12/2026,5\njunk\n31/02/2026,1\n"
        result = csvio.import_balances(self.conn, self.account, text)
        self.assertEqual(result["imported"], 1)
        self.assertEqual([e["line"] for e in result["errors"]], [2, 4, 5])

    def test_newest_first_file_keeps_the_end_of_day_balance(self):
        text = "date,balance\n02/12/2026,300\n02/12/2026,200\n01/12/2026,100\nabc,1\n"
        result = csvio.import_balances(self.conn, self.account, text)
        self.assertEqual(self.snapshots(), [("2026-12-01", 10000), ("2026-12-02", 30000)])
        self.assertEqual([e["line"] for e in result["errors"]], [5])

    def test_oldest_first_file_keeps_the_end_of_day_balance(self):
        text = "date,balance\n01/12/2026,100\n02/12/2026,200\n02/12/2026,300\n"
        csvio.import_balances(self.conn, self.account, text)
        self.assertEqual(self.snapshots(), [("2026-12-01", 10000), ("2026-12-02", 30000)])

    def test_balance_column_preferred_over_amount(self):
        csvio.import_balances(self.conn, self.account, "date,amount,balance\n2026-12-01,-3,97\n")
        self.assertEqual(self.snapshots(), [("2026-12-01", 9700)])

    def test_amount_column_accepted(self):
        csvio.import_balances(self.conn, self.account, "DATE,Amount\n2026-12-01,97\n")
        self.assertEqual(self.snapshots(), [("2026-12-01", 9700)])

    def test_missing_columns(self):
        for text in ("date,value\n2026-12-01,1\n", ""):
            result = csvio.import_balances(self.conn, self.account, text)
            self.assertEqual(result["imported"], 0)
            self.assertEqual(result["errors"][0]["line"], 1)

    def test_broken_csv_does_not_crash(self):
        result = csvio.import_balances(self.conn, self.account, "date,balance\n2026-12-01," + "9" * 200000)
        self.assertEqual(result["imported"], 0)
        self.assertTrue(result["errors"])

    def test_export_round_trip_takes_only_that_account(self):
        other = accounts.create_account(self.conn, "Card", "credit_card")
        accounts.set_balance(self.conn, self.account, "2026-12-01", -105)
        accounts.set_balance(self.conn, other, "2026-12-01", 999)
        text = csvio.export_csv(self.conn)
        self.assertTrue(text.startswith("account,type,date,balance"))
        copy = db.connect(":memory:")
        self.addCleanup(copy.close)
        db.init(copy)
        target = accounts.create_account(copy, "Bank, Main", "current_savings")
        result = csvio.import_balances(copy, target, text)
        self.assertEqual(result["imported"], 1)
        self.assertEqual(len(result["errors"]), 1)
        self.assertEqual(accounts.list_snapshots(copy, target), [{"date": "2026-12-01", "pence": -105}])


class BackupAndResetTests(DbCase):
    def test_reset_needs_confirm_word(self):
        account = accounts.create_account(self.conn, "A", "cash_isa")
        pots.create_pot(self.conn, "P", 1, "2030-01-01", account)
        for body in ({}, {"confirm": "reset"}):
            self.assertEqual(api.dispatch(self.conn, "POST", "/api/reset", {}, body)[0], 400)
        self.assertEqual(len(accounts.list_accounts(self.conn)), 1)
        self.assertEqual(api.dispatch(self.conn, "POST", "/api/reset", {}, {"confirm": "RESET"})[0], 200)
        self.assertEqual(accounts.list_accounts(self.conn), [])
        self.assertEqual(pots.list_pots(self.conn, "2026-12-17"), [])


class DownloadTests(ServerCase):
    def test_import_export_and_backup_over_http(self):
        account = self.json("/api/accounts", "POST", {"name": "A", "type": "current_savings"})[1]["id"]
        result = self.json("/api/accounts/%d/import" % account, "POST",
                           {"csv": "date,balance\n2026-12-01,5\n"})
        self.assertEqual(result, (200, {"imported": 1, "errors": []}))
        status, headers, raw = self.request("/api/export.csv")
        self.assertEqual(status, 200)
        self.assertIn("finance-export.csv", headers["Content-Disposition"])
        self.assertIn(b"A,current_savings,2026-12-01,5.00", raw)
        status, headers, raw = self.request("/api/backup")
        self.assertEqual(status, 200)
        self.assertIn("finance-backup.db", headers["Content-Disposition"])
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "copy.db")
            with open(path, "wb") as handle:
                handle.write(raw)
            conn = db.connect(path)
            try:
                self.assertEqual(accounts.list_accounts(conn)[0]["current_pence"], 500)
            finally:
                conn.close()


if __name__ == "__main__":
    unittest.main()
