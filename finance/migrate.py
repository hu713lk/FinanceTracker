"""In-place schema upgrades, tracked with PRAGMA user_version."""
import datetime

VERSION = 2

_STEPS = {
    1: ("ALTER TABLE accounts ADD COLUMN deleted_at TEXT NULL",
        "ALTER TABLE pots ADD COLUMN deleted_at TEXT NULL",
        "CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)"),
    2: ("CREATE TABLE IF NOT EXISTS account_assumptions ("
        "account_id INTEGER PRIMARY KEY REFERENCES accounts(id) ON DELETE CASCADE, "
        "annual_rate REAL NOT NULL, monthly_contribution_pence INTEGER NOT NULL DEFAULT 0)",
        "CREATE TABLE IF NOT EXISTS targets (id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "name TEXT NOT NULL, amount_pence INTEGER NOT NULL, target_date TEXT NOT NULL, "
        "deleted_at TEXT NULL)"),
}


def _version(conn) -> int:
    return conn.execute("PRAGMA user_version").fetchone()[0]


def upgrade(conn) -> None:
    if _version(conn) >= VERSION:
        return
    # Lock first, so two copies starting together cannot both apply a step.
    conn.execute("BEGIN IMMEDIATE")
    try:
        for version in range(_version(conn) + 1, VERSION + 1):
            for statement in _STEPS[version]:
                conn.execute(statement)
            conn.execute("PRAGMA user_version = %d" % version)
        conn.commit()
    except BaseException:
        conn.rollback()
        raise


def purge_deleted(conn, today: str, days: int = 30) -> int:
    """Permanently removes rows deleted more than `days` ago."""
    cutoff = (datetime.date.fromisoformat(today) - datetime.timedelta(days=days)).isoformat()
    purged = 0
    with conn:
        # Snapshots and contributions go with their account (ON DELETE CASCADE).
        for table in ("pots", "accounts", "targets"):
            purged += conn.execute(
                "DELETE FROM %s WHERE deleted_at < ?" % table, (cutoff,)).rowcount
    return purged
