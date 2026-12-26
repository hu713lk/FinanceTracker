"""Copies of the database: made, rotated, checked and restored."""
import datetime
import os
import re
import shutil
import sqlite3
import tempfile
import threading
from contextlib import closing

from . import db, migrate

_NAME = re.compile(r"finance-(\d{8}-\d{6})-([a-z0-9-]+)\.db")
_LOCK = threading.Lock()  # so two backups cannot take the same name
_AUTO_KEPT, _OTHER_KEPT = 8, 5
_NOT_A_BACKUP = "That file is not a backup of this app"


def folder_for(db_path: str) -> str:
    return os.path.join(os.path.dirname(os.path.abspath(db_path)), "backups")


def is_name(name: str) -> bool:
    return bool(_NAME.fullmatch(name))


def _copy(source_path: str, target_path: str) -> None:
    """With the SQLite backup API, so the copy is consistent while the app runs."""
    uri = "file:%s?mode=ro" % _uri_path(source_path)
    with closing(sqlite3.connect(uri, uri=True)) as source, closing(sqlite3.connect(target_path)) as target:
        source.backup(target)


def _uri_path(path: str) -> str:
    text = os.path.abspath(path).replace("\\", "/")
    for character, escape in (("%", "%25"), ("?", "%3f"), ("#", "%23")):
        text = text.replace(character, escape)
    return text if text.startswith("/") else "/" + text


def create_backup(db_path: str, backup_dir: str, label: str = "auto") -> str:
    os.makedirs(backup_dir, exist_ok=True)
    with _LOCK:
        moment = datetime.datetime.now().replace(microsecond=0)
        while True:  # a later second rather than overwriting one just made
            path = os.path.join(backup_dir, "finance-%s-%s.db" % (moment.strftime("%Y%m%d-%H%M%S"), label))
            if not os.path.exists(path):
                break
            moment += datetime.timedelta(seconds=1)
        partial = path + ".partial"
        try:
            _copy(db_path, partial)
            os.replace(partial, path)
        finally:
            if os.path.exists(partial):
                os.remove(partial)
    return path


SECOND_KEY = "backup_folder"
_SECOND_NAME = "Finance Tracker backups"  # our own folder inside theirs, so tidying up touches nothing else


def second_folder(db_path: str):
    """The folder the user chose for a second copy, or None."""
    with closing(db.connect(db_path)) as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (SECOND_KEY,)).fetchone()
    return row[0] if row else None


def set_second_folder(conn, db_path: str, folder: str) -> None:
    folder = (folder if isinstance(folder, str) else "").strip().strip('"')
    if not folder:
        with conn:
            conn.execute("DELETE FROM settings WHERE key = ?", (SECOND_KEY,))
        return
    if not os.path.isabs(folder) or not os.path.isdir(folder):
        raise ValueError("That folder was not found. Paste its full address, such as E:\\Backups")
    folder = os.path.realpath(folder)
    home = os.path.realpath(os.path.dirname(os.path.abspath(db_path)))
    if os.path.normcase(folder + os.sep).startswith(os.path.normcase(home + os.sep)):
        raise ValueError("Choose a folder away from the app's own data, ideally on another disk")
    try:
        inside = os.path.join(folder, _SECOND_NAME)
        os.makedirs(inside, exist_ok=True)
        with tempfile.TemporaryFile(dir=inside):
            pass
    except OSError:
        raise ValueError("The app cannot save to that folder. Choose another.")
    with conn:
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (SECOND_KEY, folder))


def copy_to_second(db_path: str) -> bool:
    """Copies the newest backup across if it is not there yet, so a missed one is caught up later.

    False without a second folder. Raises OSError if the folder cannot be reached.
    """
    folder = second_folder(db_path)
    newest = list_backups(folder_for(db_path))[:1]
    if not folder or not newest:
        return False
    if not os.path.isdir(folder):  # never make it, since an unplugged drive would go unnoticed
        raise FileNotFoundError(folder)
    inside = os.path.join(folder, _SECOND_NAME)
    os.makedirs(inside, exist_ok=True)
    target = os.path.join(inside, newest[0]["name"])
    if not os.path.exists(target):
        partial = target + ".partial"
        try:
            shutil.copyfile(os.path.join(folder_for(db_path), newest[0]["name"]), partial)
            os.replace(partial, target)
        finally:
            if os.path.exists(partial):
                os.remove(partial)
        rotate(inside)
    return True


def list_backups(backup_dir: str) -> "list[dict]":
    """Newest first."""
    found = []
    try:
        with os.scandir(backup_dir) as entries:
            for entry in entries:
                match = _NAME.fullmatch(entry.name)
                if match and entry.is_file():
                    created = datetime.datetime.strptime(match.group(1), "%Y%m%d-%H%M%S")
                    found.append({"name": entry.name, "size_bytes": entry.stat().st_size,
                                  "created": created.isoformat(), "label": match.group(2)})
    except (FileNotFoundError, NotADirectoryError):
        return []
    return sorted(found, key=lambda b: (b["created"], b["name"]), reverse=True)


def rotate(backup_dir: str) -> "list[str]":
    """Trims the automatic kinds. Ones made by hand are never deleted."""
    seen, deleted = {}, []
    for backup in list_backups(backup_dir):
        label = backup["label"]
        kind = "pre-upgrade" if label.startswith("pre-upgrade") else label
        if kind == "manual":
            continue
        seen[kind] = seen.get(kind, 0) + 1
        if seen[kind] > (_AUTO_KEPT if kind == "auto" else _OTHER_KEPT):
            os.remove(os.path.join(backup_dir, backup["name"]))
            deleted.append(backup["name"])
    return deleted


def _worth_keeping(db_path: str) -> bool:
    """Not sample data, and not an app nobody has put anything in."""
    with closing(db.connect(db_path)) as conn:
        sample = conn.execute("SELECT value FROM settings WHERE key = 'sample_mode'").fetchone()
        if sample and sample[0] == "1":
            return False
        return any(conn.execute("SELECT 1 FROM %s LIMIT 1" % table).fetchone()
                   for table in ("accounts", "pots", "targets", "notes"))


def auto_backup_if_due(db_path: str, backup_dir: str, today: str, every_days: int = 7):
    """The new backup's path, or None when none was needed."""
    if not _worth_keeping(db_path):
        return None
    newest = list_backups(backup_dir)
    if newest:
        age = datetime.date.fromisoformat(today) - datetime.date.fromisoformat(newest[0]["created"][:10])
        if age.days <= every_days:
            return None
    path = create_backup(db_path, backup_dir, "auto")
    rotate(backup_dir)
    return path


def validate_backup(path: str) -> None:
    try:
        with open(path, "rb") as handle:
            header = handle.read(16)
        if header != b"SQLite format 3\x00":
            raise ValueError(_NOT_A_BACKUP)
        with closing(sqlite3.connect("file:%s?mode=ro" % _uri_path(path), uri=True)) as conn:
            if [row[0] for row in conn.execute("PRAGMA integrity_check")] != ["ok"]:
                raise ValueError("That backup is damaged")
            if not conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'accounts'").fetchone():
                raise ValueError(_NOT_A_BACKUP)
            if migrate.current_version(conn) > migrate.LATEST:
                raise ValueError("That backup was made by a newer version of the app. Update the app first.")
    except (sqlite3.Error, OSError):
        raise ValueError(_NOT_A_BACKUP)


def _prepare(upload_path: str, staged: str) -> None:
    """A copy of the upload, brought up to date and read back, before anything is replaced."""
    from .accounts import list_accounts, net_worth_history
    try:
        _copy(upload_path, staged)
        with closing(db.connect(staged)) as conn:
            db.init(conn)
            list_accounts(conn)
            net_worth_history(conn)
    except Exception:  # whatever is wrong with it, it is not one of ours
        raise ValueError(_NOT_A_BACKUP)


def restore(db_path: str, backup_dir: str, upload_path: str) -> None:
    """Replaces the database. The caller must have closed every connection to it."""
    validate_backup(upload_path)
    # Beside the database, so the final swap is a single rename.
    work = tempfile.mkdtemp(prefix="restore-", dir=os.path.dirname(os.path.abspath(db_path)))
    try:
        staged = os.path.join(work, "finance.db")
        _prepare(upload_path, staged)
        if os.path.exists(db_path):
            try:
                create_backup(db_path, backup_dir, "pre-restore")
            except (OSError, sqlite3.Error):
                raise ValueError("Could not back up your current data first. Nothing was changed.")
        try:
            os.replace(staged, db_path)
        except OSError:
            raise ValueError("The database is in use. Close other copies of the app and try again.")
    finally:
        shutil.rmtree(work, ignore_errors=True)
    try:
        rotate(backup_dir)
    except OSError:
        pass  # tidying up can wait
