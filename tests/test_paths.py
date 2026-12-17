import os
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

from finance import paths

ROOT = pathlib.Path(__file__).resolve().parent.parent


class PathTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = pathlib.Path(tmp.name)
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("FINANCE_DATA_DIR", None)

    def test_env_var_wins_and_folder_is_created(self):
        wanted = self.tmp / "a b é" / "nested"
        os.environ["FINANCE_DATA_DIR"] = str(wanted)
        with mock.patch.object(sys, "frozen", True, create=True):
            self.assertEqual(paths.data_dir(), wanted)
        self.assertTrue(wanted.is_dir())

    def test_frozen_uses_the_per_user_folder(self):
        home = self.tmp / "home"
        cases = {"win32": self.tmp / "FinanceTracker",
                 "darwin": home / "Library" / "Application Support" / "FinanceTracker",
                 "linux": home / ".local" / "share" / "FinanceTracker"}
        os.environ["APPDATA"] = str(self.tmp)
        for platform, expected in cases.items():
            with self.subTest(platform=platform), \
                    mock.patch.object(sys, "frozen", True, create=True), \
                    mock.patch.object(sys, "platform", platform), \
                    mock.patch.object(pathlib.Path, "home", return_value=home):
                self.assertEqual(paths.data_dir(), expected)
                self.assertTrue(expected.is_dir())

    def test_source_mode_uses_data_beside_the_server(self):
        with mock.patch.object(pathlib.Path, "mkdir"):
            self.assertEqual(paths.data_dir(), ROOT / "data")

    def test_resource_path(self):
        self.assertFalse(paths.is_frozen())
        self.assertTrue(paths.resource_path("static").is_dir())
        with mock.patch.object(sys, "frozen", True, create=True), \
                mock.patch.object(sys, "_MEIPASS", str(self.tmp), create=True):
            self.assertTrue(paths.is_frozen())
            self.assertEqual(paths.resource_path("static"), self.tmp / "static")


if __name__ == "__main__":
    unittest.main()
