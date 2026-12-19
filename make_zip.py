"""Builds the zip to share with friends: python make_zip.py

Only the files listed here are packed, so personal data can never slip in.
"""
import os
import zipfile

from finance.version import VERSION

ROOT = os.path.dirname(os.path.abspath(__file__))
FILES = ("server.py", "start.bat", "start.command", "README.md")
FOLDERS = {"finance": (".py",), "static": (".html", ".js", ".css", ".md")}
LINE_ENDINGS = {"start.bat": b"\r\n", "start.command": b"\n"}


def _names(src_dir):
    yield from FILES
    for folder, extensions in FOLDERS.items():
        for parent, dirs, files in os.walk(os.path.join(src_dir, folder)):
            dirs.sort()
            for name in sorted(files):
                if name.endswith(extensions):
                    yield os.path.relpath(os.path.join(parent, name), src_dir).replace(os.sep, "/")


def zip_name() -> str:
    return "finance-tracker-%s.zip" % VERSION


def build(src_dir: str, out_path: str) -> list:
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    names = list(_names(src_dir))
    with zipfile.ZipFile(out_path, "w") as archive:
        for name in names:
            with open(os.path.join(src_dir, name), "rb") as handle:
                data = handle.read()
            if name in LINE_ENDINGS:
                data = data.replace(b"\r\n", b"\n").replace(b"\n", LINE_ENDINGS[name])
            info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3  # Unix, so macOS keeps the run permission
            info.external_attr = (0o100755 if name == "start.command" else 0o100644) << 16
            archive.writestr(info, data)
    return names


if __name__ == "__main__":
    out = os.path.join(ROOT, "dist", zip_name())
    build(ROOT, out)
    print("Created", out)
