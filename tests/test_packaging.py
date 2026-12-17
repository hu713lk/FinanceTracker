import os
import shutil
import tempfile
import unittest
import zipfile

import make_zip

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class PackagingTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.src = os.path.join(tmp.name, "src")
        shutil.copytree(ROOT, self.src, ignore=shutil.ignore_patterns(".git", "data", "dist", "build", ".venv", ".superpowers"))
        private = ["data/finance.db", "static/finance-backup.db", "finance/__pycache__/x.pyc",
                   "finance-export.csv", "finance-backup.db", "my-design.md", "docs/plan.md", ".git/config"]
        for name in private:
            path = os.path.join(self.src, name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w") as handle:
                handle.write("private")
        self.out = os.path.join(self.src, "dist", "app.zip")
        self.names = make_zip.build(self.src, self.out)

    def test_contains_the_app_and_nothing_private(self):
        with zipfile.ZipFile(self.out) as archive:
            self.assertEqual(sorted(archive.namelist()), sorted(self.names))
        for name in ["server.py", "static/index.html", "static/app.js", "static/vendor/chart.umd.js",
                     "static/vendor/chart.LICENSE.md", "finance/api.py", "start.bat", "start.command",
                     "README.md"]:
            self.assertIn(name, self.names)
        for name in self.names:
            self.assertTrue(
                name in ("server.py", "start.bat", "start.command", "README.md")
                or name.startswith(("finance/", "static/")), name)
            self.assertFalse(name.endswith((".db", ".csv", ".pyc")), name)

    def test_launchers_have_the_right_line_endings_and_permissions(self):
        with zipfile.ZipFile(self.out) as archive:
            mac = archive.read("start.command")
            self.assertNotIn(b"\r", mac)
            self.assertTrue(mac.startswith(b"#!/bin/sh"))
            self.assertEqual(archive.getinfo("start.command").external_attr >> 16 & 0o111, 0o111)
            windows = archive.read("start.bat")
            self.assertEqual(windows.count(b"\n"), windows.count(b"\r\n"))


if __name__ == "__main__":
    unittest.main()
