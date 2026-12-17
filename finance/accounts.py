import datetime

from .defaults import DEFAULT_RATES
from .validate import check_date, clean_name, require, set_deleted

TYPES = ("current_savings", "cash_isa", "stocks_isa", "lifetime_isa", "pension",
         "stock_plan", "other_holding", "credit_card")
LIABILITY = "credit_card"


def _check_type(value):
    if value not in TYPES:
        raise ValueError("Choose an account type")
    return value


def create_account(conn, name: str, type: str, provider: str = "",
                   opening_pence: int = None, date: str = None) -> int:
    with conn:  # one transaction: a bad date leaves no half-made account
        account_id = conn.execute(
            "INSERT INTO accounts (name, type, provider) VALUES (?, ?, ?)",
            (clean_name(name), _check_type(type), str(provider or "").strip()[:100])).lastrowid
        if opening_pence is not None:
            upsert_balance(conn, account_id, date or datetime.date.today().isoformat(), opening_pence)
    return account_id


def update_account(conn, account_id: int, name=None, type=None, provider=None) -> None:
    row = require(conn, "accounts", account_id)
    with conn:
        conn.execute(
            "UPDATE accounts SET name = ?, type = ?, provider = ? WHERE id = ?",
            (row["name"] if name is None else clean_name(name),
             row["type"] if type is None else _check_type(type),
             row["provider"] if provider is None else str(provider).strip()[:100],
             account_id))


def delete_account(conn, account_id: int, today: str = None) -> None:
    set_deleted(conn, "accounts", account_id, today or datetime.date.today().isoformat())


def restore_account(conn, account_id: int) -> None:
    set_deleted(conn, "accounts", account_id, None)


def list_accounts(conn) -> list:
    rows = conn.execute("""
        SELECT a.id, a.name, a.type, a.provider,
               COALESCE((SELECT pence FROM snapshots s WHERE s.account_id = a.id
                         ORDER BY date DESC LIMIT 1), 0) AS current_pence
        FROM accounts a WHERE a.deleted_at IS NULL ORDER BY a.name COLLATE NOCASE, a.id""")
    return [dict(row, is_liability=row["type"] == LIABILITY,
                 default_rate=DEFAULT_RATES[row["type"]]) for row in rows]


def check_balance_date(date: str) -> str:
    # There is no way to delete one balance, and a future one would stay "current".
    if check_date(date) > datetime.date.today().isoformat():
        raise ValueError("A balance date cannot be in the future")
    return date


def upsert_balance(conn, account_id: int, date: str, pence: int) -> None:
    """Does not commit, so callers can save several things together."""
    conn.execute(
        "INSERT INTO snapshots (account_id, date, pence) VALUES (?, ?, ?) "
        "ON CONFLICT (account_id, date) DO UPDATE SET pence = excluded.pence",
        (account_id, check_balance_date(date), pence))


def set_balance(conn, account_id: int, date: str, pence: int) -> None:
    require(conn, "accounts", account_id)
    with conn:
        upsert_balance(conn, account_id, date, pence)


def period_start(period: str, today: str):
    """The earliest date a chart period shows, or None for everything."""
    if period == "all":
        return None
    years = {"1y": 1, "5y": 5}.get(period)
    if years is None:
        raise ValueError("Choose 1y, 5y or all")
    end = datetime.date.fromisoformat(today)
    if (end.month, end.day) == (2, 29):
        end = end.replace(day=28)
    return end.replace(year=end.year - years).isoformat()


def _since(points: list, since) -> list:
    """Points from `since`, led by the value carried forward to it."""
    if since is None:
        return points
    inside = [p for p in points if p["date"] >= since]
    before = [p for p in points if p["date"] < since]
    if inside and before and inside[0]["date"] > since:
        inside.insert(0, dict(before[-1], date=since))
    return inside


def list_snapshots(conn, account_id: int, since: str = None) -> list:
    require(conn, "accounts", account_id)
    rows = conn.execute(
        "SELECT date, pence FROM snapshots WHERE account_id = ? ORDER BY date", (account_id,))
    return _since([dict(row) for row in rows], since)


def net_worth(conn) -> dict:
    assets = liabilities = 0
    by_type = {}
    for account in list_accounts(conn):
        pence = account["current_pence"]
        by_type[account["type"]] = by_type.get(account["type"], 0) + pence
        if account["is_liability"]:
            liabilities += pence
        else:
            assets += pence
    return {"assets_pence": assets, "liabilities_pence": liabilities,
            "net_pence": assets - liabilities, "by_type": by_type}


def net_worth_history(conn, since: str = None) -> list:
    rows = conn.execute("""
        SELECT s.date, s.account_id, s.pence, a.type FROM snapshots s
        JOIN accounts a ON a.id = s.account_id
        WHERE a.deleted_at IS NULL ORDER BY s.date""")
    latest = {}
    history = {}
    total = 0
    for row in rows:
        value = -row["pence"] if row["type"] == LIABILITY else row["pence"]
        total += value - latest.get(row["account_id"], 0)
        latest[row["account_id"]] = value
        history[row["date"]] = total
    return _since([{"date": date, "net_pence": pence} for date, pence in history.items()], since)
