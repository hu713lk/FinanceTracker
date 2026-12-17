"""Funds, shares and gold inside an investment account. Their total is the account's balance."""
import datetime
import math

from .accounts import HOLDING_TYPES, check_balance_date, upsert_balance
from .money import parse_unit_price
from .validate import NotFound, clean_name, require

KINDS = ("fund", "share", "gold", "cash", "other")
_MAX_UNITS = 1e12
_DUST = 1e-9  # below this, a float left over from selling is nothing


def _round(pence: float) -> int:
    return math.floor(pence + 0.5)  # as the browser's Math.round does


def _units(value, allow_zero: bool = False) -> float:
    if not (0 < value < _MAX_UNITS or (allow_zero and value == 0)):  # also False for NaN
        raise ValueError("Enter a number of units above zero")
    return float(value)


def _cost(pence: int) -> int:
    if not 0 <= pence < 10 ** 14:
        raise ValueError("The amount paid cannot be negative")
    return pence


def _check_kind(kind):
    if kind not in KINDS:
        raise ValueError("Choose fund, share, gold, cash or other")
    return kind


def _label(text) -> str:
    return str(text or "").strip()[:20] or "units"


def _check_account(conn, account_id: int) -> None:
    if require(conn, "accounts", account_id)["type"] not in HOLDING_TYPES:
        raise ValueError("This type of account cannot have holdings")


def _holding(conn, holding_id: int, deleted: bool = False):
    """A holding whose account is still there."""
    row = require(conn, "holdings", holding_id, deleted=deleted)
    require(conn, "accounts", row["account_id"])
    return row


def _price_on(conn, holding_id: int, date: str):
    """The price on or before a date, else the first one after it, else None."""
    row = conn.execute("SELECT price_pence FROM holding_prices WHERE holding_id = ? AND date <= ? "
                       "ORDER BY date DESC LIMIT 1", (holding_id, date)).fetchone()
    row = row or conn.execute("SELECT price_pence FROM holding_prices WHERE holding_id = ? "
                              "ORDER BY date LIMIT 1", (holding_id,)).fetchone()
    return row["price_pence"] if row else None


def _write_balance(conn, account_id: int, date: str) -> None:
    """Does not commit. With no price at all, a typed balance is left alone."""
    priced = []
    for row in conn.execute("SELECT id, units FROM holdings WHERE account_id = ? AND deleted_at IS NULL",
                            (account_id,)).fetchall():
        price = _price_on(conn, row["id"], date)
        if price is not None:
            priced.append(_round(row["units"] * price))
    if priced:
        upsert_balance(conn, account_id, date, sum(priced))


def _today() -> str:
    return datetime.date.today().isoformat()


def create(conn, account_id: int, name: str, kind: str, units: float, cost_pence: int,
           unit_label: str = "units") -> int:
    _check_account(conn, account_id)
    with conn:
        return conn.execute(
            "INSERT INTO holdings (account_id, name, kind, unit_label, units, cost_pence) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (account_id, clean_name(name), _check_kind(kind), _label(unit_label),
             _units(units), _cost(cost_pence))).lastrowid


def _save(conn, row, units: float, cost_pence: int) -> None:
    """Does not commit."""
    conn.execute("UPDATE holdings SET units = ?, cost_pence = ? WHERE id = ?",
                 (round(units, 9), cost_pence, row["id"]))
    _write_balance(conn, row["account_id"], _today())


def update(conn, holding_id: int, name=None, kind=None, units=None, cost_pence=None,
           unit_label=None) -> None:
    """Corrects a holding's details."""
    row = _holding(conn, holding_id)
    units = row["units"] if units is None else _units(units, allow_zero=True)
    cost_pence = row["cost_pence"] if cost_pence is None else _cost(cost_pence)
    with conn:
        conn.execute("UPDATE holdings SET name = ?, kind = ?, unit_label = ? WHERE id = ?",
                     (row["name"] if name is None else clean_name(name),
                      row["kind"] if kind is None else _check_kind(kind),
                      row["unit_label"] if unit_label is None else _label(unit_label), holding_id))
        _save(conn, row, units, cost_pence)


def add_purchase(conn, holding_id: int, units: float, cost_pence: int) -> None:
    row = _holding(conn, holding_id)
    with conn:
        _save(conn, row, row["units"] + _units(units), _cost(row["cost_pence"] + _cost(cost_pence)))


def sell(conn, holding_id: int, units: float) -> None:
    """Cost goes down in proportion, so what is left keeps its average cost."""
    row = _holding(conn, holding_id)
    units = _units(units)
    left = row["units"] - units
    if left < -_DUST:
        raise ValueError("You only hold %s %s" % (format(row["units"], "g"), row["unit_label"]))
    with conn:
        if left < _DUST:
            _save(conn, row, 0.0, 0)
        else:
            _save(conn, row, left, _round(row["cost_pence"] * left / row["units"]))


def delete(conn, holding_id: int, today: str = None) -> None:
    row = _holding(conn, holding_id)
    with conn:
        conn.execute("UPDATE holdings SET deleted_at = ? WHERE id = ?", (today or _today(), holding_id))
        _write_balance(conn, row["account_id"], _today())


def restore(conn, holding_id: int) -> None:
    row = _holding(conn, holding_id, deleted=True)
    _check_account(conn, row["account_id"])
    with conn:
        conn.execute("UPDATE holdings SET deleted_at = NULL WHERE id = ?", (holding_id,))
        _write_balance(conn, row["account_id"], _today())


def set_price(conn, holding_id: int, date: str, price_pence: float) -> None:
    _holding(conn, holding_id)
    with conn:
        _store_price(conn, holding_id, date, price_pence)


def _store_price(conn, holding_id: int, date: str, price_pence: float) -> None:
    if not 0 <= price_pence < 10 ** 14:
        raise ValueError("A price cannot be negative")
    conn.execute("INSERT OR REPLACE INTO holding_prices VALUES (?, ?, ?)",
                 (holding_id, check_balance_date(date), price_pence))


def parse_prices(conn, prices: dict):
    """({id: (account_id, pence)}, {id: (name, message)}) for typed prices."""
    parsed, errors = {}, {}
    for holding_id, text in prices.items():
        name = "a deleted holding"
        try:
            row = _holding(conn, holding_id)
            name = row["name"]
            parsed[holding_id] = (row["account_id"], parse_unit_price(text))
        except (ValueError, NotFound) as err:
            errors[holding_id] = (name, str(err))
    return parsed, errors


def apply_prices(conn, date: str, parsed: dict) -> list:
    """Saves parsed prices and the balances that follow. Does not commit."""
    for holding_id, (account_id, pence) in parsed.items():
        _store_price(conn, holding_id, date, pence)
    updated = sorted({account_id for account_id, pence in parsed.values()})
    for account_id in updated:
        _write_balance(conn, account_id, date)
    return updated


def record_prices(conn, date: str, prices: dict) -> dict:
    check_balance_date(date)
    parsed, errors = parse_prices(conn, prices)
    if errors:
        raise ValueError("Nothing was saved. " + "; ".join("%s: %s" % e for e in errors.values()))
    with conn:
        return {"updated_accounts": apply_prices(conn, date, parsed)}


def list_for_account(conn, account_id: int) -> list:
    require(conn, "accounts", account_id)
    result = []
    for row in conn.execute("SELECT * FROM holdings WHERE account_id = ? AND deleted_at IS NULL "
                            "ORDER BY name COLLATE NOCASE, id", (account_id,)).fetchall():
        price = _price_on(conn, row["id"], "9999-12-31")
        value = 0 if price is None else _round(row["units"] * price)
        gain = None if price is None else value - row["cost_pence"]
        result.append({
            "id": row["id"], "name": row["name"], "kind": row["kind"], "unit_label": row["unit_label"],
            "units": row["units"], "price_pence": price or 0, "has_price": price is not None,
            "value_pence": value, "cost_pence": row["cost_pence"], "gain_pence": gain,
            "gain_percent": None if gain is None or not row["cost_pence"]
            else round(gain * 100 / row["cost_pence"], 2)})
    return result


def summary(conn) -> dict:
    """Totals over priced holdings; a missing price is not a loss."""
    rows = []
    for account in conn.execute("SELECT id FROM accounts WHERE deleted_at IS NULL").fetchall():
        rows += list_for_account(conn, account["id"])
    priced = [r for r in rows if r["has_price"]]
    value = sum(r["value_pence"] for r in priced)
    cost = sum(r["cost_pence"] for r in priced)
    return {"value_pence": value, "cost_pence": cost, "gain_pence": value - cost,
            "holdings": len(rows), "unpriced": len(rows) - len(priced)}
