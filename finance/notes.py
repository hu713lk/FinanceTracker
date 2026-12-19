"""Notes, with an optional date to be reminded on."""
import datetime

from .validate import check_date, require, set_deleted


def create(conn, text: str, account_id: int = None, remind_on: str = None) -> int:
    if not isinstance(text, str) or not 1 <= len(text.strip()) <= 500:
        raise ValueError("Write a note of 1 to 500 characters")
    if account_id is not None:
        require(conn, "accounts", account_id)
    if remind_on is not None:
        check_date(remind_on)
    with conn:
        return conn.execute(
            "INSERT INTO notes (account_id, text, remind_on, created_at) VALUES (?, ?, ?, ?)",
            (account_id, text.strip(), remind_on, datetime.date.today().isoformat())).lastrowid


def list(conn, account_id: int = None) -> "list[dict]":
    """Live notes, without those of deleted accounts. Unfinished and soonest first."""
    rows = conn.execute("""
        SELECT n.id, n.account_id, n.text, n.remind_on, n.done, n.created_at
        FROM notes n LEFT JOIN accounts a ON a.id = n.account_id
        WHERE n.deleted_at IS NULL AND a.deleted_at IS NULL
        ORDER BY n.done, n.remind_on IS NULL, n.remind_on, n.id""")
    return [dict(row, done=bool(row["done"])) for row in rows
            if account_id is None or row["account_id"] == account_id]


def set_done(conn, note_id: int, done: bool) -> None:
    require(conn, "notes", note_id)
    with conn:
        conn.execute("UPDATE notes SET done = ? WHERE id = ?", (int(done), note_id))


def delete(conn, note_id: int, today: str = None) -> None:
    set_deleted(conn, "notes", note_id, today or datetime.date.today().isoformat())


def restore(conn, note_id: int) -> None:
    set_deleted(conn, "notes", note_id, None)
