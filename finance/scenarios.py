"""Saved what-ifs, compared with the retirement plan. Assumptions, not forecasts.

Each one holds only what is different, so it follows the plan, balances and income as they change.
"""
import json

from . import drawdown, retirement, settings
from .accounts import list_accounts
from .validate import NotFound, clean_name

KEY = "scenarios"
MOST = 4  # beside the plan itself, as many as can be read side by side
_KEEP_DELETED = 4  # for Undo
MAX_SHIFT = 10


def _load(conn) -> list:
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (KEY,)).fetchone()
    return json.loads(row[0]) if row else []


def _store(conn, entries: list) -> None:
    removed = [e for e in entries if e["deleted"]][-_KEEP_DELETED:]
    kept = [e for e in entries if not e["deleted"] or e in removed]
    with conn:
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (KEY, json.dumps(kept)))


def _find(entries: list, scenario_id: int, deleted: bool = False) -> dict:
    for entry in entries:
        if entry["id"] == scenario_id and entry["deleted"] == deleted:
            return entry
    raise NotFound("That scenario no longer exists")


def _room(entries: list) -> None:
    if sum(not e["deleted"] for e in entries) >= MOST:
        raise ValueError("You can keep %d scenarios. Delete one first." % MOST)


def _savable(conn) -> dict:
    return {a["id"]: a["name"] for a in list_accounts(conn) if a["type"] in drawdown.LIQUID_TYPES}


def _check(conn, name, retire_age, annual_spending_pence, extra_monthly_pence, account_id, rate_shift) -> dict:
    plan = retirement.get_plan(conn)
    if not plan:
        raise ValueError("Save your retirement plan first")
    name = clean_name(name)
    if retire_age is not None:
        if type(retire_age) is not int or not 40 <= retire_age <= 80:
            raise ValueError("Retirement age must be between 40 and 80, or empty")
        if retire_age >= plan["plan_to_age"]:
            raise ValueError("Retire before age %d, where your plan ends" % plan["plan_to_age"])
    if annual_spending_pence is not None and annual_spending_pence < 0 or extra_monthly_pence < 0:
        raise ValueError("Amounts cannot be negative")
    if type(rate_shift) not in (int, float) or not -MAX_SHIFT <= rate_shift <= MAX_SHIFT:
        raise ValueError("The growth change must be between -%d and %d" % (MAX_SHIFT, MAX_SHIFT))
    if not extra_monthly_pence:
        account_id = None
    elif account_id not in _savable(conn):
        raise ValueError("Choose an account for the extra saving")
    if retire_age is None and annual_spending_pence is None and not extra_monthly_pence and not rate_shift:
        raise ValueError("Change at least one thing from your plan")
    return {"name": name, "retire_age": retire_age, "annual_spending_pence": annual_spending_pence,
            "extra_monthly_pence": extra_monthly_pence, "account_id": account_id, "rate_shift": rate_shift}


def create(conn, name: str, retire_age: int = None, annual_spending_pence: int = None,
           extra_monthly_pence: int = 0, account_id: int = None, rate_shift: float = 0) -> int:
    """None means the same as the plan."""
    entries = _load(conn)
    _room(entries)
    values = _check(conn, name, retire_age, annual_spending_pence, extra_monthly_pence, account_id, rate_shift)
    new_id = max((e["id"] for e in entries), default=0) + 1
    _store(conn, entries + [dict(values, id=new_id, deleted=False)])
    return new_id


def update(conn, scenario_id: int, name: str, retire_age: int = None, annual_spending_pence: int = None,
           extra_monthly_pence: int = 0, account_id: int = None, rate_shift: float = 0) -> None:
    entries = _load(conn)
    entry = _find(entries, scenario_id)
    entry.update(_check(conn, name, retire_age, annual_spending_pence, extra_monthly_pence, account_id, rate_shift))
    _store(conn, entries)


def delete(conn, scenario_id: int) -> None:
    entries = _load(conn)
    entry = _find(entries, scenario_id)
    entries.remove(entry)
    _store(conn, entries + [dict(entry, deleted=True)])  # last, so the newest deletions are the ones kept


def restore(conn, scenario_id: int) -> None:
    entries = _load(conn)
    entry = _find(entries, scenario_id, deleted=True)
    _room(entries)
    entry["deleted"] = False
    _store(conn, sorted(entries, key=lambda e: (not e["deleted"], e["id"] if not e["deleted"] else 0)))


def _outcome(conn, today: str, inflation: float, plan: dict, entry: dict = None) -> dict:
    extra = {entry["account_id"]: entry["extra_monthly_pence"]} if entry and entry["account_id"] else None
    result = retirement.outlook(conn, today, inflation, plan, entry["rate_shift"] / 100 if entry else 0.0, extra)
    shown = {key: result[key] for key in (
        "months_to_retirement", "pot_at_retirement_today_pence", "depleted_age", "gap_from_age", "gap_to_age",
        "tax_today_pence", "lasts_to_plan_age")}
    return dict(shown, retire_age=plan["retire_age"], annual_spending_pence=plan["annual_spending_pence"],
                left_today_pence=result["ahead"][-1]["balance_today_pence"],
                # A point a year is plenty for a chart of several lines.
                points=result["ahead"][:-1][::12] + result["ahead"][-1:])


def compare(conn, today: str) -> dict:
    """The plan and every saved scenario, in today's money."""
    plan = retirement.get_plan(conn)
    if not plan:
        return {"configured": False}
    inflation = settings.get(conn)["inflation"] / 100
    savable = _savable(conn)
    compared = []
    for entry in _load(conn):
        if entry["deleted"]:
            continue
        changed = dict(plan)
        for key in ("retire_age", "annual_spending_pence"):
            if entry[key] is not None:
                changed[key] = entry[key]
        shown = {key: value for key, value in entry.items() if key != "deleted"}
        # The plan or the accounts can change after a scenario is saved.
        if changed["retire_age"] >= plan["plan_to_age"]:
            outcome, problem = None, "It retires at or after age %d, where your plan now ends." % plan["plan_to_age"]
        elif entry["account_id"] and entry["account_id"] not in savable:
            outcome, problem = None, "The account it saves into is no longer there."
        else:
            outcome, problem = _outcome(conn, today, inflation, changed, entry), None
        compared.append({"settings": dict(shown, account_name=savable.get(entry["account_id"])),
                         "outcome": outcome, "problem": problem})
    return {"configured": True, "plan_to_age": plan["plan_to_age"], "most": MOST,
            "current": _outcome(conn, today, inflation, plan), "scenarios": compared,
            "accounts": [{"id": i, "name": name} for i, name in savable.items()]}
