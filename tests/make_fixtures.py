"""Builds throwaway databases as each older version of the app would have left them."""
from contextlib import closing

from finance import db, migrate

# Debts and property arrived with schema 3.
_EARLY = ("current_savings", "cash_isa", "stocks_isa", "lifetime_isa", "pension", "stock_plan",
          "other_holding", "credit_card")
_FROM_3 = ("loan", "mortgage", "property")


def build(n: int, path: str) -> None:
    """A database at schema `n` (0 is from before versions were tracked), with some rows."""
    with closing(db.connect(path)) as conn:
        conn.executescript(db._SCHEMA)
        if n:
            migrate.upgrade(conn, target_version=n)
        with conn:
            for kind in _EARLY + (_FROM_3 if n >= 3 else ()):
                row = conn.execute("INSERT INTO accounts (name, type) VALUES (?, ?)", (kind, kind)).lastrowid
                conn.execute("INSERT INTO snapshots (account_id, date, pence) VALUES (?, '2026-01-01', 100)", (row,))
            conn.execute("INSERT INTO pots (name, target_pence, target_date, account_id) "
                         "VALUES ('Trip', 900, '2027-01-01', 1)")
            conn.execute("INSERT INTO contributions (account_id, date, pence) VALUES (2, '2026-05-01', 100)")
