"""Savings goals. A pot is a label on money, never a transfer."""
import datetime

from .validate import check_date, clean_name, require, set_deleted


def monthly_needed(target_pence: int, saved_pence: int, today: str, target_date: str) -> int:
    remaining = target_pence - saved_pence
    if remaining <= 0:
        return 0
    start = datetime.date.fromisoformat(today)
    end = datetime.date.fromisoformat(target_date)
    months = (end.year - start.year) * 12 + end.month - start.month - (end.day < start.day)
    return -(-remaining // max(1, months))


def _check_target(pence: int) -> int:
    if pence <= 0:
        raise ValueError("Enter a target above zero")
    return pence


def _check_account(conn, account_id):
    if account_id is not None:
        require(conn, "accounts", account_id)
    return account_id


def create_pot(conn, name: str, target_pence: int, target_date: str, account_id: int = None) -> int:
    with conn:
        return conn.execute(
            "INSERT INTO pots (name, target_pence, target_date, account_id) VALUES (?, ?, ?, ?)",
            (clean_name(name), _check_target(target_pence), check_date(target_date),
             _check_account(conn, account_id))).lastrowid


def update_pot(conn, pot_id: int, **changes) -> None:
    pot = dict(require(conn, "pots", pot_id))
    linked = pot["account_id"]
    pot.update(changes)
    # An unchanged link may point at a deleted account that could still be restored.
    if pot["account_id"] != linked:
        _check_account(conn, pot["account_id"])
    with conn:
        conn.execute(
            "UPDATE pots SET name = ?, target_pence = ?, target_date = ?, account_id = ? WHERE id = ?",
            (clean_name(pot["name"]), _check_target(pot["target_pence"]),
             check_date(pot["target_date"]), pot["account_id"], pot_id))


def delete_pot(conn, pot_id: int, today: str = None) -> None:
    set_deleted(conn, "pots", pot_id, today or datetime.date.today().isoformat())


def restore_pot(conn, pot_id: int) -> None:
    set_deleted(conn, "pots", pot_id, None)


def add_to_pot(conn, pot_id: int, pence: int) -> None:
    require(conn, "pots", pot_id)
    with conn:
        conn.execute("UPDATE pots SET saved_pence = MAX(0, saved_pence + ?) WHERE id = ?",
                     (pence, pot_id))


def list_pots(conn, today: str) -> list:
    pots = []
    live = {row["id"] for row in conn.execute("SELECT id FROM accounts WHERE deleted_at IS NULL")}
    for row in conn.execute("SELECT * FROM pots WHERE deleted_at IS NULL ORDER BY target_date, id"):
        pot = dict(row)
        # Hidden, not removed, so restoring the account brings the link back.
        if pot["account_id"] not in live:
            pot["account_id"] = None
        pot["percent"] = min(100, pot["saved_pence"] * 100 // pot["target_pence"])
        pot["monthly_needed_pence"] = monthly_needed(
            pot["target_pence"], pot["saved_pence"], today, pot["target_date"])
        pots.append(pot)
    return pots
