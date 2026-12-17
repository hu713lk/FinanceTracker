import os
import sqlite3
import tempfile
import unittest

from base import DbCase
from finance import accounts, api, db, isa, migrate, pots

OLD_ROWS = """
INSERT INTO accounts (id, name, type, provider) VALUES (1, 'ISA', 'cash_isa', 'P');
INSERT INTO snapshots (account_id, date, pence) VALUES (1, '2026-01-01', 500);
INSERT INTO contributions (account_id, date, pence) VALUES (1, '2026-05-01', 100);
INSERT INTO pots (name, target_pence, target_date, saved_pence, account_id) VALUES ('Trip', 900, '2027-01-01', 5, 1);
"""


def dump(conn):
    return list(conn.iterdump())


class UpgradeTests(unittest.TestCase):
    def test_old_database_upgrades_in_place_and_only_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            conn = db.connect(os.path.join(tmp, "finance.db"))
            try:
                conn.executescript(db._SCHEMA + OLD_ROWS)
                self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], 0)
                db.init(conn)
                self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], migrate.VERSION)
                self.assertEqual(accounts.list_accounts(conn)[0]["current_pence"], 500)
                self.assertEqual(isa.isa_summary(conn, "2026/27")["used_pence"], 100)
                pot = pots.list_pots(conn, "2026-12-17")[0]
                self.assertEqual((pot["saved_pence"], pot["account_id"]), (5, 1))
                before = dump(conn)
                migrate.upgrade(conn)
                db.init(conn)
                self.assertEqual(dump(conn), before)
            finally:
                conn.close()


class SoftDeleteTests(DbCase):
    def setUp(self):
        super().setUp()
        self.a = accounts.create_account(self.conn, "ISA", "cash_isa")
        accounts.set_balance(self.conn, self.a, "2026-12-01", 700)
        isa.add_contribution(self.conn, self.a, "2026-12-01", 50)
        self.p = pots.create_pot(self.conn, "Trip", 100, "2027-01-01", self.a)

    def call(self, method, path, body=None):
        return api.dispatch(self.conn, method, path, {}, body or {})

    def test_deleted_account_is_hidden_everywhere_and_restorable(self):
        self.assertEqual(self.call("DELETE", "/api/accounts/%d" % self.a)[0], 200)
        self.assertEqual(accounts.list_accounts(self.conn), [])
        self.assertEqual(accounts.net_worth(self.conn)["net_pence"], 0)
        self.assertEqual(accounts.net_worth_history(self.conn), [])
        self.assertEqual(isa.isa_summary(self.conn, "2026/27")["by_account"], [])
        self.assertEqual(self.call("GET", "/api/accounts/%d/snapshots" % self.a)[0], 404)
        self.assertNotIn("ISA", self.call("GET", "/api/export.csv")[1].data.decode("utf-8-sig"))
        self.assertEqual([d["name"] for d in self.call("GET", "/api/deleted")[1]["accounts"]], ["ISA"])
        self.assertEqual(self.call("POST", "/api/accounts/%d/restore" % self.a)[0], 200)
        self.assertEqual(accounts.net_worth(self.conn)["net_pence"], 700)
        self.assertEqual(pots.list_pots(self.conn, "2026-12-17")[0]["account_id"], self.a)

    def test_deleted_pot_is_hidden_and_restorable(self):
        self.assertEqual(self.call("DELETE", "/api/pots/%d" % self.p)[0], 200)
        self.assertEqual(pots.list_pots(self.conn, "2026-12-17"), [])
        self.assertEqual(self.call("POST", "/api/pots/%d/add" % self.p, {"amount": "1"})[0], 404)
        self.assertEqual(self.call("GET", "/api/deleted")[1]["pots"][0]["name"], "Trip")
        self.assertEqual(self.call("POST", "/api/pots/%d/restore" % self.p)[0], 200)
        self.assertEqual(len(pots.list_pots(self.conn, "2026-12-17")), 1)
        self.assertEqual(self.call("POST", "/api/pots/999/restore")[0], 404)

    def test_purge_after_thirty_days(self):
        other = accounts.create_account(self.conn, "New", "pension")
        accounts.delete_account(self.conn, self.a, today="2026-11-16")   # 31 days
        accounts.delete_account(self.conn, other, today="2026-12-12")    # 5 days
        self.assertEqual(migrate.purge_deleted(self.conn, "2026-12-17"), 1)
        ids = [r["id"] for r in self.conn.execute("SELECT id FROM accounts")]
        self.assertEqual(ids, [other])
        for table in ("snapshots", "contributions"):
            self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM %s" % table).fetchone()[0], 0)

    def test_settings(self):
        self.assertEqual(self.call("GET", "/api/settings")[1]["theme"], "dark")
        for bad in ({"theme": "pink"}, {"theme": ["dark"]}, {}):
            self.assertEqual(self.call("PUT", "/api/settings", bad)[0], 400)
        self.assertEqual(self.call("PUT", "/api/settings", {"theme": "light"})[0], 200)
        self.assertEqual(self.call("GET", "/api/settings")[1]["theme"], "light")
        self.call("POST", "/api/reset", {"confirm": "RESET"})
        self.assertEqual(self.call("GET", "/api/settings")[1]["theme"], "light")


class SettingsPersistTests(unittest.TestCase):
    def test_new_connection_sees_setting(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "finance.db")
            for body, expected in [({"theme": "light"}, "light"), (None, "light")]:
                conn = db.connect(path)
                try:
                    db.init(conn)
                    if body:
                        api.dispatch(conn, "PUT", "/api/settings", {}, body)
                    self.assertEqual(api.dispatch(conn, "GET", "/api/settings", {}, {})[1]["theme"], expected)
                finally:
                    conn.close()


if __name__ == "__main__":
    unittest.main()
