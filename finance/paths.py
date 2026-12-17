"""Where the app's files live, both from source and as a packaged exe."""
import os
import pathlib
import sys

_ROOT = pathlib.Path(__file__).resolve().parent.parent
_APP = "FinanceTracker"


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def _user_folder() -> pathlib.Path:
    if sys.platform == "win32":
        base = os.environ.get("APPDATA")
        return (pathlib.Path(base) if base else pathlib.Path.home() / "AppData" / "Roaming") / _APP
    if sys.platform == "darwin":
        return pathlib.Path.home() / "Library" / "Application Support" / _APP
    return pathlib.Path.home() / ".local" / "share" / _APP


def data_dir() -> pathlib.Path:
    override = os.environ.get("FINANCE_DATA_DIR")
    if override:
        folder = pathlib.Path(override).resolve()
    else:
        folder = _user_folder() if is_frozen() else _ROOT / "data"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def resource_path(relative: str) -> pathlib.Path:
    return (pathlib.Path(sys._MEIPASS) if is_frozen() else _ROOT) / relative
