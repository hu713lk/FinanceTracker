import os
import shutil
import sqlite3

from . import migrate

_SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    type TEXT NOT NULL,
    provider TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    date TEXT NOT NULL,
    pence INTEGER NOT NULL,
    UNIQUE (account_id, date)
);
CREATE TABLE IF NOT EXISTS contributions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    date TEXT NOT NULL,
    pence INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS pots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    target_pence INTEGER NOT NULL,
    target_date TEXT NOT NULL,
    saved_pence INTEGER NOT NULL DEFAULT 0,
    account_id INTEGER REFERENCES accounts(id) ON DELETE SET NULL
);
"""


def connect(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init(conn: sqlite3.Connection) -> None:
    conn.executescript(_SCHEMA)
    conn.commit()
    migrate.upgrade(conn)


def open_database(path: str, warnings: list = None) -> sqlite3.Connection:
    """Opens or creates the database, backing up an older one before upgrading it.

    A backup that cannot be made is reported in `warnings` rather than stopping the app.
    """
    existed = os.path.isfile(path) and os.path.getsize(path) > 0
    conn = connect(path)
    try:
        before = migrate.current_version(conn)
        if existed and before < migrate.LATEST:
            folder = os.path.join(os.path.dirname(os.path.abspath(path)), "backups")
            try:
                os.makedirs(folder, exist_ok=True)
                shutil.copyfile(path, os.path.join(
                    folder, "pre-upgrade-v%d-to-v%d.db" % (before, migrate.LATEST)))
            except OSError:
                if warnings is not None:
                    warnings.append("Could not make a backup before updating your data.")
        init(conn)
    except BaseException:
        conn.close()
        raise
    return conn
