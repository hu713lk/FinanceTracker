import os
import unittest

import build_exe


class BuildConfigTests(unittest.TestCase):
    def test_arguments(self):
        args = build_exe.pyinstaller_args()
        self.assertEqual(args[0], "desktop.py")
        for flag in ("--onedir", "--noconsole", "--noconfirm"):
            self.assertIn(flag, args)
        self.assertEqual(args[args.index("--name") + 1], "FinanceTracker")
        self.assertEqual(args[args.index("--collect-all") + 1], "webview")

    def test_only_static_is_bundled_as_data(self):
        args = build_exe.pyinstaller_args()
        added = [args[i + 1] for i, arg in enumerate(args) if arg == "--add-data"]
        self.assertEqual(added, ["static" + os.pathsep + "static"])
        # The user's database folder must never be packed.
        self.assertFalse([a for a in args if a == "data" or "finance.db" in a])


if __name__ == "__main__":
    unittest.main()
