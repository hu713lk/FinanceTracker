"""In-place schema upgrades, tracked with PRAGMA user_version."""
import datetime

LATEST = 5
VERSION = LATEST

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
    # Everything cascades, so purging an old deleted account cannot fail at startup.
    3: ("CREATE TABLE IF NOT EXISTS debt_terms ("
        "account_id INTEGER PRIMARY KEY REFERENCES accounts(id) ON DELETE CASCADE, "
        "apr REAL NOT NULL, monthly_payment_pence INTEGER NOT NULL, "
        "credit_limit_pence INTEGER NULL, term_months INTEGER NULL)",
        "CREATE TABLE IF NOT EXISTS holdings (id INTEGER PRIMARY KEY, "
        "account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE, "
        "name TEXT NOT NULL, kind TEXT NOT NULL, unit_label TEXT NOT NULL DEFAULT 'units', "
        "units REAL NOT NULL, cost_pence INTEGER NOT NULL DEFAULT 0, deleted_at TEXT NULL)",
        "CREATE TABLE IF NOT EXISTS holding_prices ("
        "holding_id INTEGER NOT NULL REFERENCES holdings(id) ON DELETE CASCADE, "
        "date TEXT NOT NULL, price_pence REAL NOT NULL, PRIMARY KEY (holding_id, date))",
        "CREATE TABLE IF NOT EXISTS property_links ("
        "property_id INTEGER PRIMARY KEY REFERENCES accounts(id) ON DELETE CASCADE, "
        "mortgage_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE)"),
    4: ("CREATE TABLE IF NOT EXISTS pension_terms ("
        "account_id INTEGER PRIMARY KEY REFERENCES accounts(id) ON DELETE CASCADE, "
        "employer_monthly_pence INTEGER NOT NULL DEFAULT 0)",
        "ALTER TABLE contributions ADD COLUMN source TEXT NOT NULL DEFAULT 'employee'",
        "CREATE TABLE IF NOT EXISTS recurring (id INTEGER PRIMARY KEY, "
        "account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE, "
        "monthly_pence INTEGER NOT NULL, day_of_month INTEGER NOT NULL, start_date TEXT NOT NULL, "
        "end_date TEXT NULL, last_applied TEXT NULL, source TEXT NOT NULL DEFAULT 'employee', "
        "deleted_at TEXT NULL)",
        "CREATE TABLE IF NOT EXISTS notes (id INTEGER PRIMARY KEY, "
        "account_id INTEGER NULL REFERENCES accounts(id) ON DELETE CASCADE, text TEXT NOT NULL, "
        "remind_on TEXT NULL, done INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, "
        "deleted_at TEXT NULL)"),
    # Card payments: the day of the month, when tracking began, and the last month paid (YYYY-MM).
    5: ("ALTER TABLE debt_terms ADD COLUMN due_day INTEGER NULL",
        "ALTER TABLE debt_terms ADD COLUMN due_from TEXT NULL",
        "ALTER TABLE debt_terms ADD COLUMN paid_month TEXT NULL"),
}


def current_version(conn) -> int:
    return conn.execute("PRAGMA user_version").fetchone()[0]


def upgrade(conn, target_version: int = None) -> None:
    target = LATEST if target_version is None else target_version
    if current_version(conn) >= target:
        return
    # Lock first, so two copies starting together cannot both apply a step.
    conn.execute("BEGIN IMMEDIATE")
    try:
        for version in range(current_version(conn) + 1, target + 1):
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
        for table in ("recurring", "notes", "holdings", "pots", "accounts", "targets"):
            purged += conn.execute(
                "DELETE FROM %s WHERE deleted_at < ?" % table, (cutoff,)).rowcount
    return purged
