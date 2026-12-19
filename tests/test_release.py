import os
import shutil
import tempfile
import unittest
import zipfile

import build_exe
import make_zip
from finance import version

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def private_paths(zip_path):
    """Entries that could carry someone's data."""
    with zipfile.ZipFile(zip_path) as archive:
        return [n for n in archive.namelist()
                if {"data", "backups"} & set(n.split("/")) or n.endswith((".db", ".log"))]


def touch(*parts):
    path = os.path.join(*parts)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as handle:
        handle.write("x")


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name

    def test_names_carry_the_version(self):
        self.assertEqual(build_exe.release_name(), "FinanceTracker-%s-windows.zip" % version.VERSION)
        self.assertEqual(make_zip.zip_name(), "finance-tracker-%s.zip" % version.VERSION)

    def test_changelog_covers_this_version(self):
        with open(os.path.join(ROOT, "CHANGELOG.md"), encoding="utf-8") as handle:
            self.assertRegex(handle.read(), r"(?m)^## %s\b" % version.VERSION.replace(".", r"\."))

    def test_source_zip_has_no_data(self):
        source = os.path.join(self.tmp, "src")
        shutil.copytree(ROOT, source, ignore=shutil.ignore_patterns(
            ".git", "data", "backups", "dist", "build", ".venv", ".superpowers"))
        for private in ("data/finance.db", "data/backups/finance-20260101-000000-auto.db",
                        "backups/finance-20260101-000000-auto.db"):
            touch(source, private)
        out = os.path.join(self.tmp, make_zip.zip_name())
        make_zip.build(source, out)
        self.assertEqual(private_paths(out), [])

    def test_exe_zip_leaves_out_anything_a_trial_run_left_behind(self):
        app = os.path.join(self.tmp, "dist", "FinanceTracker")
        for name in ("FinanceTracker.exe", "_internal/static/app.js", "_internal/lib/data/table.txt",
                     "data/finance.db", "backups/finance-20260101-000000-auto.db", "finance.db",
                     "desktop.log"):
            touch(app, name)
        out = build_exe.make_release_zip(app, os.path.join(self.tmp, "dist"))
        self.assertEqual(os.path.basename(out), build_exe.release_name())
        with zipfile.ZipFile(out) as archive:
            self.assertEqual(sorted(archive.namelist()), [
                "FinanceTracker/FinanceTracker.exe", "FinanceTracker/_internal/lib/data/table.txt",
                "FinanceTracker/_internal/static/app.js"])


if __name__ == "__main__":
    unittest.main()
