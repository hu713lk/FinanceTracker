"""One-off money in or out, and career breaks, at dates to come. Every projection includes them.

Amounts are in today's money, so they rise with inflation until they happen.
"""
from . import drawdown, saved
from .accounts import list_accounts
from .validate import check_date, clean_name, whole_months

KEY = "events"
MOST = 20
KINDS = ("money_in", "money_out", "break")


def _usable(conn) -> dict:
    """Accounts money can go into or come out of on any date, so not pensions or property."""
    return {a["id"]: a["name"] for a in list_accounts(conn)
            if a["type"] in drawdown.LIQUID_TYPES and a["type"] != "pension"}


def _check(conn, today, kind, name, date, amount_pence, account_id, months) -> dict:
    if kind not in KINDS:
        raise ValueError("Choose what kind of event it is")
    if check_date(date) <= today:
        raise ValueError("Choose a date after today")
    if kind == "break":
        if type(months) is not int or not 1 <= months <= 120:
            raise ValueError("A break can last from 1 to 120 months")
        if amount_pence < 0:
            raise ValueError("Amounts cannot be negative")
    elif amount_pence <= 0:
        raise ValueError("Enter an amount above zero")
    if not amount_pence:
        account_id = None  # a break with nothing to take out
    elif account_id not in _usable(conn):
        raise ValueError("Choose an account, other than a pension")
    return {"kind": kind, "name": clean_name(name), "date": date, "amount_pence": amount_pence,
            "account_id": account_id, "months": months if kind == "break" else None}


def create(conn, today: str, kind: str, name: str, date: str, amount_pence: int, account_id: int = None,
           months: int = None) -> int:
    return saved.add(conn, KEY, _check(conn, today, kind, name, date, amount_pence, account_id, months),
                     MOST, "events")


def delete(conn, event_id: int) -> None:
    saved.delete(conn, KEY, event_id)


def restore(conn, event_id: int) -> None:
    saved.restore(conn, KEY, event_id, MOST, "events")


def list_all(conn, today: str) -> dict:
    usable = _usable(conn)
    found = [dict(e, account_name=usable.get(e["account_id"]), passed=e["date"] <= today,
                  account_missing=e["account_id"] is not None and e["account_id"] not in usable)
             for e in saved.live(conn, KEY)]
    return {"events": sorted(found, key=lambda e: (e["date"], e["id"])),
            "accounts": [{"id": i, "name": name} for i, name in usable.items()]}


def schedule(conn, today: str, working_months: int, inflation: float) -> tuple:
    """({account id: {month: [(name, pence)]}}, months when nothing is paid in).

    A break ends at retirement, because living costs come out of savings from then on anyway.
    """
    changes, away = {}, set()
    for event in saved.live(conn, KEY):
        if event["date"] <= today:
            continue
        first = max(1, whole_months(today, event["date"]))
        if event["kind"] == "break":
            months = range(first, min(first + event["months"], working_months + 1))
            away.update(months)
        else:
            months = (first,)
        if not event["amount_pence"]:
            continue
        sign = 1 if event["kind"] == "money_in" else -1
        for month in months:
            pence = sign * event["amount_pence"] * (1 + inflation) ** (month / 12)
            changes.setdefault(event["account_id"], {}).setdefault(month, []).append((event["name"], pence))
    return changes, away
