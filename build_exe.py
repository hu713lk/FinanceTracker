"""Builds the Windows app: python build_exe.py (needs requirements-build.txt)."""
import os
import sys
import zipfile

from finance.version import VERSION

ROOT = os.path.dirname(os.path.abspath(__file__))
NAME = "FinanceTracker"


def pyinstaller_args() -> list:
    return ["desktop.py", "--name", NAME, "--onedir", "--noconsole", "--noconfirm",
            "--add-data", "static" + os.pathsep + "static", "--collect-all", "webview"]


def release_name() -> str:
    return "%s-%s-windows.zip" % (NAME, VERSION)


def make_release_zip(app_dir: str, out_dir: str) -> str:
    """Zips the built app, leaving out anything a trial run may have left in it."""
    out = os.path.join(out_dir, release_name())
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for parent, dirs, files in os.walk(app_dir):
            if parent == app_dir:  # libraries further down have their own data folders
                dirs[:] = [d for d in dirs if d not in ("data", "backups")]
            dirs.sort()
            for name in sorted(files):
                if not name.endswith((".db", ".log")):
                    path = os.path.join(parent, name)
                    archive.write(path, NAME + "/" + os.path.relpath(path, app_dir).replace(os.sep, "/"))
    return out


def main() -> int:
    import PyInstaller.__main__  # build-time only

    os.chdir(ROOT)
    PyInstaller.__main__.run(pyinstaller_args())
    archive = make_release_zip(os.path.join("dist", NAME), "dist")
    print("Created", archive)
    return 0


if __name__ == "__main__":
    sys.exit(main())
