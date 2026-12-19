import os
import sqlite3
import tempfile
import unittest
from contextlib import closing

import make_fixtures
from finance import api, db, migrate, version


def counts(path):
    with closing(sqlite3.connect(path)) as conn:
        names = [r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")]
        return {name: conn.execute("SELECT COUNT(*) FROM %s" % name).fetchone()[0] for name in names}


class UpgradePathTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name

    def path(self, name):
        os.makedirs(os.path.join(self.tmp, name))
        return os.path.join(self.tmp, name, "finance.db")

    def backups(self, path):
        folder = os.path.join(os.path.dirname(path), "backups")
        return sorted(os.listdir(folder)) if os.path.isdir(folder) else []

    def open(self, path, warnings=None):
        with closing(db.open_database(path, warnings)) as conn:
            return migrate.current_version(conn)

    def test_every_older_version_upgrades_with_rows_intact_and_one_backup(self):
        for n in range(0, migrate.LATEST):
            with self.subTest(version=n):
                path = self.path("v%d" % n)
                make_fixtures.build(n, path)
                before = counts(path)
                self.assertEqual(self.open(path), migrate.LATEST)
                after = counts(path)
                self.assertEqual({k: after[k] for k in before}, before)
                made = self.backups(path)
                self.assertEqual(len(made), 1)
                self.assertIn("pre-upgrade-v%d-to-v%d" % (n, migrate.LATEST), made[0])
                copy = os.path.join(os.path.dirname(path), "backups", made[0])
                self.assertEqual(counts(copy), before)
                self.open(path)
                self.assertEqual(len(self.backups(path)), 1)

    def test_no_backup_for_a_current_or_new_database(self):
        current = self.path("current")
        make_fixtures.build(migrate.LATEST, current)
        self.open(current)
        new = self.path("new")
        self.open(new)
        self.assertEqual(self.backups(current) + self.backups(new), [])

    def test_upgrade_can_stop_at_a_version(self):
        with closing(db.connect(":memory:")) as conn:
            conn.executescript(db._SCHEMA)
            migrate.upgrade(conn, target_version=2)
            self.assertEqual(migrate.current_version(conn), 2)
            migrate.upgrade(conn)
            self.assertEqual(migrate.current_version(conn), migrate.LATEST)

    def test_a_backup_that_cannot_be_written_warns_and_still_upgrades(self):
        path = self.path("blocked")
        make_fixtures.build(1, path)
        open(os.path.join(os.path.dirname(path), "backups"), "w").close()  # a file where the folder goes
        warnings = []
        self.assertEqual(self.open(path, warnings), migrate.LATEST)
        self.assertEqual(len(warnings), 1)
        self.assertIn("backup", warnings[0])

    def test_version_route(self):
        with closing(db.connect(":memory:")) as conn:
            db.init(conn)
            self.assertEqual(api.dispatch(conn, "GET", "/api/version", {}, {}),
                             (200, {"app_version": version.VERSION, "schema_version": migrate.LATEST}))


if __name__ == "__main__":
    unittest.main()
