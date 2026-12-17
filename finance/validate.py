import datetime
import re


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


def require(conn, table: str, row_id: int):
    """Table names are fixed strings from this package, never user input."""
    row = conn.execute("SELECT * FROM %s WHERE id = ?" % table, (row_id,)).fetchone()
    if row is None:
        raise NotFound("That item no longer exists")
    return row
