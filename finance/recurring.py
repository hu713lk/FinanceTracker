"""Regular payments. ISA and pension rules also record what has been paid."""
import datetime

from . import isa, pension
from .validate import check_date, require, set_deleted

MAX_DATES = 120  # ten years; bounds the backfill of an old rule
_RECORDED = isa.ISA_TYPES + ("pension",)


def create(conn, account_id: int, monthly_pence: int, day_of_month: int, start_date: str,
           end_date: str = None, source: str = "employee") -> int:
    account = require(conn, "accounts", account_id)
    if pension.check_source(source) == "employer" and account["type"] != "pension":
        raise ValueError("Only a pension has employer payments")
    if not 0 < monthly_pence < 10 ** 14:
        raise ValueError("Enter an amount above zero")
    check_date(start_date)
    if end_date is not None and check_date(end_date) < start_date:
        raise ValueError("The end date is before the start date")
    with conn:
        return conn.execute(
            "INSERT INTO recurring (account_id, monthly_pence, day_of_month, start_date, end_date, source) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (account_id, monthly_pence, min(28, max(1, day_of_month)), start_date, end_date, source)).lastrowid


def due_dates(start_date: str, last_applied, today: str, day_of_month: int, end_date: str = None) -> list:
    """Payment dates still to record, oldest first; the most recent ones if there are too many."""
    last = min(today, end_date) if end_date else today
    year, month = int(last[:4]), int(last[5:7])
    dates = []
    while year >= 1 and len(dates) < MAX_DATES:
        date = "%04d-%02d-%02d" % (year, month, day_of_month)
        if date < start_date or (last_applied and date <= last_applied):
            break
        if date <= last:
            dates.append(date)
        year, month = (year, month - 1) if month > 1 else (year - 1, 12)
    return dates[::-1]


def apply_due(conn, today: str) -> int:
    """Records what has fallen due. Safe to run any number of times."""
    created = 0
    # Lock before reading, so two requests cannot record the same payment.
    conn.execute("BEGIN IMMEDIATE")
    try:
        for rule in conn.execute("""
                SELECT r.*, a.type FROM recurring r JOIN accounts a ON a.id = r.account_id
                WHERE r.deleted_at IS NULL AND a.deleted_at IS NULL""").fetchall():
            dates = due_dates(rule["start_date"], rule["last_applied"], today,
                              rule["day_of_month"], rule["end_date"])
            if not dates:
                continue
            if rule["type"] in _RECORDED:
                for date in dates:
                    isa.insert_contribution(conn, rule["account_id"], date, rule["monthly_pence"], rule["source"])
                created += len(dates)
            conn.execute("UPDATE recurring SET last_applied = ? WHERE id = ?", (dates[-1], rule["id"]))
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    return created


def list_rules(conn, account_id: int = None) -> list:
    rows = conn.execute("""
        SELECT r.id, r.account_id, r.monthly_pence, r.day_of_month, r.start_date, r.end_date,
               r.last_applied, r.source
        FROM recurring r JOIN accounts a ON a.id = r.account_id
        WHERE r.deleted_at IS NULL AND a.deleted_at IS NULL ORDER BY r.start_date, r.id""")
    return [dict(row) for row in rows if account_id is None or row["account_id"] == account_id]


def delete(conn, rule_id: int, today: str = None) -> None:
    set_deleted(conn, "recurring", rule_id, today or datetime.date.today().isoformat())


def restore(conn, rule_id: int) -> None:
    set_deleted(conn, "recurring", rule_id, None)


def active_monthly(conn, account_id: int, today: str) -> dict:
    """{source: pence a month} over the rules running today."""
    return {row[0]: row[1] for row in conn.execute("""
        SELECT source, SUM(monthly_pence) FROM recurring
        WHERE account_id = ? AND deleted_at IS NULL AND start_date <= ?
          AND (end_date IS NULL OR end_date >= ?) GROUP BY source""", (account_id, today, today))}


def suggested_balance(conn, account_id: int, today: str):
    """The last balance plus what has been paid in since, or None."""
    last = conn.execute("SELECT date, pence FROM snapshots WHERE account_id = ? ORDER BY date DESC LIMIT 1",
                        (account_id,)).fetchone()
    if not last:
        return None
    added = conn.execute("SELECT SUM(pence) FROM contributions WHERE account_id = ? AND date > ? AND date <= ?",
                         (account_id, last["date"], today)).fetchone()[0]
    if not added:
        return None
    return {"suggested_pence": last["pence"] + added, "added_pence": added, "since": last["date"]}
