"""Monthly check-in: every balance on one page, saved all together or not at all."""
import datetime

from . import holdings, recurring
from .accounts import TYPES, check_balance_date, list_accounts, net_worth, upsert_balance
from .money import parse_pence


class CheckinError(ValueError):
    def __init__(self, errors: dict, message: str = "Some amounts could not be read",
                 price_errors: dict = None):
        super().__init__(message)
        self.errors = errors                      # by account id
        self.price_errors = price_errors or {}    # by holding id


def rows(conn, today: str) -> list:
    result = []
    for account in sorted(list_accounts(conn), key=lambda a: TYPES.index(a["type"])):
        last = conn.execute(
            "SELECT date, pence FROM snapshots WHERE account_id = ? ORDER BY date DESC LIMIT 1",
            (account["id"],)).fetchone()
        hint = recurring.suggested_balance(conn, account["id"], today) or {}
        result.append({
            "suggested_pence": hint.get("suggested_pence"),
            "suggested_added_pence": hint.get("added_pence"),
            "account_id": account["id"], "name": account["name"], "type": account["type"],
            "provider": account["provider"], "is_liability": account["is_liability"],
            "last_pence": last["pence"] if last else None,
            "last_date": last["date"] if last else None,
            "has_holdings": account.get("has_holdings", False),
            "holdings": holdings.list_for_account(conn, account["id"])})
    return result


def _has_balances(conn) -> bool:
    return conn.execute("SELECT 1 FROM snapshots s JOIN accounts a ON a.id = s.account_id "
                        "WHERE a.deleted_at IS NULL LIMIT 1").fetchone() is not None


def save(conn, date: str, balances: dict, prices: dict = None) -> dict:
    check_balance_date(date)
    listed = list_accounts(conn)
    names = {account["id"]: account["name"] for account in listed}
    held = {account["id"] for account in listed if account.get("has_holdings")}
    parsed, errors = {}, {}
    for account_id, text in balances.items():
        if isinstance(text, str) and not text.strip():
            continue
        try:
            if account_id not in names:
                raise ValueError("That account no longer exists")
            if account_id in held:
                raise ValueError("Update the prices instead")
            parsed[account_id] = parse_pence(text)
        except ValueError as err:
            errors[account_id] = str(err)
    typed = {holding_id: text for holding_id, text in (prices or {}).items()
             if not (isinstance(text, str) and not text.strip())}
    priced, price_errors = holdings.parse_prices(conn, typed)
    if errors or price_errors:
        bad = [names.get(account_id, "a deleted account")
               + (" (update the prices instead)" if account_id in held else "") for account_id in errors]
        bad += [name for name, message in price_errors.values()]
        raise CheckinError(errors, "Nothing was saved. Check: %s" % ", ".join(bad),
                           {holding_id: message for holding_id, (name, message) in price_errors.items()})
    before = net_worth(conn)["net_pence"] if _has_balances(conn) else None
    with conn:
        for account_id, pence in parsed.items():
            upsert_balance(conn, account_id, date, pence)
        updated = holdings.apply_prices(conn, date, priced)
    after = net_worth(conn)["net_pence"]
    return {"saved": len(parsed) + len(updated), "net_pence": after,
            "gain_pence": holdings.summary(conn)["gain_pence"],
            "change_pence": None if before is None else after - before}


def days_since_update(conn, today: str):
    newest = conn.execute("SELECT MAX(s.date) FROM snapshots s JOIN accounts a "
                          "ON a.id = s.account_id WHERE a.deleted_at IS NULL").fetchone()[0]
    if newest is None:
        return None
    return (datetime.date.fromisoformat(today) - datetime.date.fromisoformat(newest)).days
