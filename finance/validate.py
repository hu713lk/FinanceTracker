import datetime
import re


def whole_months(start: str, end: str) -> int:
    """Complete months from one ISO date to another; negative if end is earlier."""
    a, b = datetime.date.fromisoformat(start), datetime.date.fromisoformat(end)
    return (b.year - a.year) * 12 + b.month - a.month - (b.day < a.day)


class NotFound(LookupError):
    pass


def check_date(value) -> str:
    if isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        try:
            datetime.date.fromisoformat(value)
            return value
        except ValueError:
            pass
    raise ValueError("Enter a valid date")


def clean_name(value) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Enter a name")
    return value.strip()[:100]


def require(conn, table: str, row_id: int, deleted: bool = False):
    """A live row, or with deleted=True a deleted one.

    Table names are fixed strings from this package, never user input.
    """
    row = conn.execute("SELECT * FROM %s WHERE id = ?" % table, (row_id,)).fetchone()
    if row is None or (row["deleted_at"] is not None) != deleted:
        raise NotFound("That item no longer exists")
    return row


def set_deleted(conn, table: str, row_id: int, when) -> None:
    """Soft delete with a date, or restore with None."""
    require(conn, table, row_id, deleted=when is None)
    with conn:
        conn.execute("UPDATE %s SET deleted_at = ? WHERE id = ?" % table, (when, row_id))


def list_deleted(conn, table: str) -> list:
    rows = conn.execute("SELECT id, name, deleted_at FROM %s WHERE deleted_at IS NOT NULL "
                        "ORDER BY deleted_at DESC, id DESC" % table)
    return [dict(row) for row in rows]
