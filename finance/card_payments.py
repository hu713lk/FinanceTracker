"""When each credit card payment is due. A date stays due until it is marked paid."""
import calendar
import datetime

from .validate import check_date, require


def _shift(month: str, by: int) -> str:
    """"2026-12", 1 -> "2027-01"."""
    count = int(month[:4]) * 12 + int(month[5:7]) - 1 + by
    return "%04d-%02d" % (count // 12, count % 12 + 1)


def _date_in(month: str, day: int) -> str:
    last = calendar.monthrange(int(month[:4]), int(month[5:7]))[1]
    return "%s-%02d" % (month, min(day, last))


def next_due(due_day: int, due_from: str, paid_month: str = None) -> str:
    """The first unpaid due date on or after the day tracking began. It can be in the past."""
    month = due_from[:7]
    if paid_month:
        month = max(month, _shift(paid_month, 1))
    date = _date_in(month, due_day)
    return date if date >= due_from else _date_in(_shift(month, 1), due_day)


def upcoming(conn, today: str) -> list:
    """The next unpaid payment on each card with a due day, soonest first."""
    now = datetime.date.fromisoformat(today)
    found = []
    for row in conn.execute("""
            SELECT a.id, a.name, t.due_day, t.due_from, t.paid_month, t.monthly_payment_pence
            FROM debt_terms t JOIN accounts a ON a.id = t.account_id
            WHERE a.deleted_at IS NULL AND a.type = 'credit_card' AND t.due_day IS NOT NULL
            ORDER BY a.name COLLATE NOCASE, a.id"""):
        date = next_due(row["due_day"], row["due_from"], row["paid_month"])
        found.append({"account_id": row["id"], "name": row["name"], "date": date,
                      "days_until": (datetime.date.fromisoformat(date) - now).days,
                      "payment_pence": row["monthly_payment_pence"]})
    return sorted(found, key=lambda p: p["date"])


def _tracked(conn, account_id: int):
    require(conn, "accounts", account_id)
    row = conn.execute("SELECT due_day, due_from, paid_month FROM debt_terms "
                       "WHERE account_id = ? AND due_day IS NOT NULL", (account_id,)).fetchone()
    if row is None:
        raise ValueError("Save a payment due day for this card first")
    return row


def _set_paid(conn, account_id: int, month: str) -> None:
    conn.execute("UPDATE debt_terms SET paid_month = ? WHERE account_id = ?", (month, account_id))


def mark_paid(conn, account_id: int, date: str) -> None:
    """Names the date paid, so a second click or an old tab cannot skip a month."""
    month = check_date(date)[:7]
    with conn:
        conn.execute("BEGIN IMMEDIATE")  # before reading, so two requests cannot overwrite each other
        row = _tracked(conn, account_id)
        if row["paid_month"] and month <= row["paid_month"]:
            return
        if date != next_due(*row):
            raise ValueError("That payment date has changed. Reload the page and try again")
        _set_paid(conn, account_id, month)


def undo_paid(conn, account_id: int, date: str) -> None:
    month = check_date(date)[:7]
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        if _tracked(conn, account_id)["paid_month"] == month:
            _set_paid(conn, account_id, _shift(month, -1))
