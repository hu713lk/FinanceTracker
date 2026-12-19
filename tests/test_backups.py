import os
import sqlite3
import tempfile
import threading
import time
import unittest
from contextlib import closing
from unittest import mock

import make_fixtures
import server
from finance import accounts, backups, db, migrate
from helpers import ServerCase

OCTET = {"Content-Type": "application/octet-stream"}


def names(folder):
    return [b["name"] for b in backups.list_backups(folder)]


def make_db(path, *account_names):
    with closing(db.open_database(path)) as conn:
        for name in account_names:
            accounts.create_account(conn, name, "current_savings", opening_pence=100)


def account_names(path):
    with closing(db.connect(path)) as conn:
        return sorted(a["name"] for a in accounts.list_accounts(conn))


def read(path):
    with open(path, "rb") as handle:
        return handle.read()


class FolderCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        self.db = os.path.join(tmp.name, "finance.db")
        self.folder = os.path.join(tmp.name, "backups")
        make_db(self.db, "First")

    def fake(self, stamp, label):
        os.makedirs(self.folder, exist_ok=True)
        name = "finance-%s-%s.db" % (stamp, label)
        open(os.path.join(self.folder, name), "wb").close()
        return name


class BackupTests(FolderCase):
    def test_backup_is_a_usable_copy_with_a_stamped_name(self):
        path = backups.create_backup(self.db, self.folder, "manual")
        self.assertRegex(os.path.basename(path), r"^finance-\d{8}-\d{6}-manual\.db$")
        self.assertEqual(account_names(path), ["First"])
        listed = backups.list_backups(self.folder)[0]
        self.assertEqual((listed["name"], listed["label"]), (os.path.basename(path), "manual"))
        self.assertEqual(listed["size_bytes"], os.path.getsize(path))
        self.assertRegex(listed["created"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d$")

    def test_ten_made_at_once_are_all_kept_apart_then_rotate_keeps_eight(self):
        made = [os.path.basename(backups.create_backup(self.db, self.folder)) for _ in range(10)]
        self.assertEqual(len(set(made)), 10)
        self.assertEqual(sorted(backups.rotate(self.folder)), sorted(made[:2]))
        self.assertEqual(sorted(names(self.folder)), sorted(made[2:]))

    def test_each_kind_rotates_on_its_own_and_manual_ones_are_kept(self):
        for day in range(1, 8):
            self.fake("202601%02d-000000" % day, "pre-restore")
            self.fake("202601%02d-000000" % day, "pre-upgrade-v%d-to-v4" % (day % 3))
            self.fake("202601%02d-000000" % day, "manual")
        for day in range(1, 10):
            self.fake("202602%02d-000000" % day, "auto")
        backups.rotate(self.folder)
        labels = [b["label"] for b in backups.list_backups(self.folder)]
        self.assertEqual(labels.count("auto"), 8)
        self.assertEqual(labels.count("pre-restore"), 5)
        self.assertEqual(sum(1 for x in labels if x.startswith("pre-upgrade")), 5)
        self.assertEqual(labels.count("manual"), 7)

    def test_newest_first_and_other_files_ignored(self):
        old = self.fake("20260101-000000", "auto")
        new = self.fake("20260301-000000", "manual")
        open(os.path.join(self.folder, "notes.txt"), "w").close()
        self.assertEqual(names(self.folder), [new, old])
        self.assertEqual(backups.list_backups(os.path.join(self.tmp, "nowhere")), [])

    def test_auto_backup_only_when_the_newest_is_old(self):
        self.fake("20261216-120000", "auto")
        self.assertIsNone(backups.auto_backup_if_due(self.db, self.folder, "2026-12-19"))
        made = backups.auto_backup_if_due(self.db, self.folder, "2026-12-24")
        self.assertIsNotNone(made)
        self.assertEqual(account_names(made), ["First"])

    def test_auto_backup_waits_for_something_to_back_up_and_skips_sample_data(self):
        empty = os.path.join(self.tmp, "empty", "finance.db")
        os.makedirs(os.path.dirname(empty))
        make_db(empty)
        self.assertIsNone(backups.auto_backup_if_due(empty, self.folder, "2026-12-19"))
        with closing(db.connect(self.db)) as conn, conn:
            conn.execute("INSERT INTO settings (key, value) VALUES ('sample_mode', '1')")
        self.assertIsNone(backups.auto_backup_if_due(self.db, self.folder, "2026-12-19"))


class ValidateTests(FolderCase):
    def file(self, name, data=None, script=None):
        path = os.path.join(self.tmp, name)
        if script:
            with closing(sqlite3.connect(path)) as conn:
                conn.executescript(script)
        else:
            with open(path, "wb") as handle:
                handle.write(data)
        return path

    def test_rejects_what_is_not_a_backup_of_this_app(self):
        bad = [self.file("text.db", b"hello there"), self.file("empty.db", b""),
               self.file("junk.db", b"SQLite format 3\x00" + b"\x07" * 4000),
               self.file("other.db", script="CREATE TABLE things (id INTEGER)"),
               self.file("alien.db", script="CREATE TABLE accounts (x TEXT)")]
        before = read(self.db)
        for path in bad:
            with self.subTest(path=os.path.basename(path)):
                with self.assertRaises(ValueError):
                    backups.restore(self.db, self.folder, path)
                self.assertEqual(read(self.db), before)
        self.assertEqual(sorted(os.listdir(self.tmp)), sorted(
            ["finance.db"] + [os.path.basename(p) for p in bad]))

    def test_newer_version_is_named(self):
        path = self.file("new.db", script="CREATE TABLE accounts (id INTEGER); PRAGMA user_version = %d"
                                          % (migrate.LATEST + 1))
        with self.assertRaisesRegex(ValueError, "newer version"):
            backups.validate_backup(path)

    def test_round_trip_keeps_a_pre_restore_copy(self):
        saved = backups.create_backup(self.db, self.folder, "manual")
        make_db(self.db, "Second")
        backups.restore(self.db, self.folder, saved)
        self.assertEqual(account_names(self.db), ["First"])
        kept = [b for b in backups.list_backups(self.folder) if b["label"] == "pre-restore"]
        self.assertEqual(account_names(os.path.join(self.folder, kept[0]["name"])), ["First", "Second"])
        self.assertTrue(os.path.exists(saved))

    def test_an_older_backup_is_upgraded_as_it_is_restored(self):
        old = os.path.join(self.tmp, "old.db")
        make_fixtures.build(1, old)
        before = read(old)
        backups.restore(self.db, self.folder, old)
        with closing(db.connect(self.db)) as conn:
            self.assertEqual(migrate.current_version(conn), migrate.LATEST)
        self.assertEqual(len(account_names(self.db)), 8)
        self.assertEqual(read(old), before)

    def test_nothing_is_replaced_if_the_current_data_cannot_be_saved_first(self):
        saved = backups.create_backup(self.db, os.path.join(self.tmp, "elsewhere"), "manual")
        open(self.folder, "w").close()  # a file where the folder goes
        make_db(self.db, "Second")
        with self.assertRaisesRegex(ValueError, "Nothing was changed"):
            backups.restore(self.db, self.folder, saved)
        self.assertEqual(account_names(self.db), ["First", "Second"])


class RouteTests(ServerCase):
    def setUp(self):
        super().setUp()
        self.json("/api/accounts", "POST", {"name": "First", "type": "current_savings"})

    def test_back_up_download_and_restore(self):
        status, made = self.json("/api/backups", "POST")
        self.assertEqual(status, 200)
        listed = self.json("/api/backups")[1]["backups"]
        self.assertEqual(listed[0]["name"], made["name"])
        status, headers, data = self.request("/api/backups/" + made["name"])
        self.assertEqual(status, 200)
        self.assertIn(made["name"], headers["Content-Disposition"])
        self.json("/api/accounts", "POST", {"name": "Second", "type": "pension"})
        status, _, raw = self.request("/api/restore", "POST", data, OCTET)
        self.assertEqual(status, 200, raw)
        self.assertEqual([a["name"] for a in self.json("/api/accounts")[1]["accounts"]], ["First"])
        self.assertEqual(os.listdir(os.path.dirname(self.db_path)).count("finance.db"), 1)
        self.assertFalse([n for n in os.listdir(os.path.dirname(self.db_path)) if n.endswith(".upload")])

    def test_a_folder_or_disk_that_cannot_take_it_says_so(self):
        with mock.patch.object(backups, "_copy", side_effect=sqlite3.OperationalError("disk is full")):
            status, reply = self.json("/api/backups", "POST")
        self.assertEqual(status, 400)
        self.assertIn("backups folder", reply["error"])

    def test_download_only_serves_backup_names(self):
        for name in ("../x.db", "..%2Fx.db", "finance.db", "finance-20260101-000000-auto.db/x",
                     "finance-20260101-000000-auto.db"):
            with self.subTest(name=name):
                self.assertEqual(self.request("/api/backups/" + name)[0], 404)

    def test_restore_refuses_bad_uploads(self):
        before = read(self.db_path)
        status, _, raw = self.request("/api/restore", "POST", b"not a database", OCTET)
        self.assertEqual(status, 400)
        self.assertIn(b"backup", raw)
        self.assertEqual(self.request("/api/restore", "POST", b"x", {"Content-Type": "text/plain"})[0], 415)
        self.assertEqual(self.request("/api/restore", "POST", b"x", dict(OCTET, Host="evil.example"))[0], 403)
        self.assertEqual(self.request("/api/restore")[0], 404)
        self.assertEqual(read(self.db_path), before)
        with mock.patch.object(server, "MAX_UPLOAD", 10):
            self.assertEqual(self.request("/api/restore", "POST", b"x" * 11, OCTET)[0], 413)

    def test_status_is_quiet_when_all_is_well(self):
        self.assertEqual(self.json("/api/status"), (200, {"warning": None}))


class StartupTests(FolderCase):
    def start(self):
        httpd = server.make_server(self.db, port=18765)
        self.addCleanup(httpd.server_close)
        return httpd

    def test_startup_makes_the_weekly_backup(self):
        self.assertIsNone(self.start().warning)
        self.assertEqual([b["label"] for b in backups.list_backups(self.folder)], ["auto"])

    def test_an_unwritable_backup_folder_warns_instead_of_stopping(self):
        open(self.folder, "w").close()
        self.assertIn("backup", self.start().warning)


class GateTests(unittest.TestCase):
    def test_replacing_waits_for_requests_and_holds_new_ones(self):
        gate, order = server.Gate(), []
        inside, leave = threading.Event(), threading.Event()

        def request():
            with gate.shared():
                inside.set()
                leave.wait(5)
                order.append("first request")

        def replace():
            with gate.exclusive():
                order.append("replace")

        def later():
            with gate.shared():
                order.append("later request")

        threads = [threading.Thread(target=f) for f in (request, replace, later)]
        threads[0].start()
        inside.wait(5)
        threads[1].start()
        time.sleep(0.1)
        threads[2].start()
        time.sleep(0.1)
        self.assertEqual(order, [])
        leave.set()
        for thread in threads:
            thread.join(5)
        self.assertEqual(order, ["first request", "replace", "later request"])


if __name__ == "__main__":
    unittest.main()
