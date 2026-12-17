"""Builds the Windows app: python build_exe.py (needs requirements-build.txt)."""
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
NAME = "FinanceTracker"


def pyinstaller_args() -> list:
    return ["desktop.py", "--name", NAME, "--onedir", "--noconsole", "--noconfirm",
            "--add-data", "static" + os.pathsep + "static", "--collect-all", "webview"]


def main() -> int:
    import PyInstaller.__main__  # build-time only

    os.chdir(ROOT)
    PyInstaller.__main__.run(pyinstaller_args())
    archive = shutil.make_archive(os.path.join("dist", NAME + "-windows"), "zip", "dist", NAME)
    print("Created", archive)
    return 0


if __name__ == "__main__":
    sys.exit(main())
