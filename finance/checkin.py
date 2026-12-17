"""Monthly check-in: every balance on one page, saved all together or not at all."""
import datetime

from .accounts import TYPES, check_balance_date, list_accounts, net_worth, upsert_balance
from .money import parse_pence


class CheckinError(ValueError):
    def __init__(self, errors: dict, message: str = "Some amounts could not be read"):
        super().__init__(message)
        self.errors = errors


def rows(conn, today: str) -> list:
    result = []
    for account in sorted(list_accounts(conn), key=lambda a: TYPES.index(a["type"])):
        last = conn.execute(
            "SELECT date, pence FROM snapshots WHERE account_id = ? ORDER BY date DESC LIMIT 1",
            (account["id"],)).fetchone()
        result.append({
            "account_id": account["id"], "name": account["name"], "type": account["type"],
            "provider": account["provider"], "is_liability": account["is_liability"],
            "last_pence": last["pence"] if last else None,
            "last_date": last["date"] if last else None})
    return result


def _has_balances(conn) -> bool:
    return conn.execute("SELECT 1 FROM snapshots s JOIN accounts a ON a.id = s.account_id "
                        "WHERE a.deleted_at IS NULL LIMIT 1").fetchone() is not None


def save(conn, date: str, balances: dict) -> dict:
    check_balance_date(date)
    names = {account["id"]: account["name"] for account in list_accounts(conn)}
    parsed, errors = {}, {}
    for account_id, text in balances.items():
        if isinstance(text, str) and not text.strip():
            continue
        try:
            if account_id not in names:
                raise ValueError("That account no longer exists")
            parsed[account_id] = parse_pence(text)
        except ValueError as err:
            errors[account_id] = str(err)
    if errors:
        bad = ", ".join(names.get(account_id, "a deleted account") for account_id in errors)
        raise CheckinError(errors, "Nothing was saved. Check: %s" % bad)
    before = net_worth(conn)["net_pence"] if _has_balances(conn) else None
    with conn:
        for account_id, pence in parsed.items():
            upsert_balance(conn, account_id, date, pence)
    after = net_worth(conn)["net_pence"]
    return {"saved": len(parsed), "net_pence": after,
            "change_pence": None if before is None else after - before}


def days_since_update(conn, today: str):
    newest = conn.execute("SELECT MAX(s.date) FROM snapshots s JOIN accounts a "
                          "ON a.id = s.account_id WHERE a.deleted_at IS NULL").fetchone()[0]
    if newest is None:
        return None
    return (datetime.date.fromisoformat(today) - datetime.date.fromisoformat(newest)).days
