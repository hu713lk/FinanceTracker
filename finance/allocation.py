"""What the assets are made of. Debts are shown apart."""
import json
import math

from .accounts import list_accounts
from .holdings import list_for_account

CLASSES = ["Cash", "Investments", "Pension", "Property", "Gold & other"]
_BY_TYPE = {"current_savings": "Cash", "cash_isa": "Cash", "stocks_isa": "Investments",
            "lifetime_isa": "Investments", "stock_plan": "Investments", "pension": "Pension",
            "property": "Property", "other_holding": "Gold & other"}
_KEY = "allocation_target"


def _class_of(kind: str, account_type: str) -> str:
    if kind in ("fund", "share"):
        return "Pension" if account_type == "pension" else "Investments"
    return "Cash" if kind == "cash" else "Gold & other"


def summarise(conn) -> dict:
    pence = dict.fromkeys(CLASSES, 0)
    debt = 0
    for account in list_accounts(conn):
        balance = account["current_pence"]
        if account["is_liability"]:
            debt += balance
            continue
        held = list_for_account(conn, account["id"]) if account.get("has_holdings") else []
        if sum(h["value_pence"] for h in held):
            for holding in held:
                pence[_class_of(holding["kind"], account["type"])] += holding["value_pence"]
        elif balance < 0:
            debt -= balance
        else:
            pence[_BY_TYPE[account["type"]]] += balance
    total = sum(pence.values())
    classes = [{"class": name, "pence": value, "percent": round(value * 100 / total, 1)}
               for name, value in pence.items() if value]
    if classes:  # the largest takes up the rounding
        largest = max(classes, key=lambda c: c["pence"])
        largest["percent"] = round(largest["percent"] + 100 - sum(c["percent"] for c in classes), 1)
    return {"total_pence": total, "debt_pence": debt, "classes": classes}


def get_target(conn):
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (_KEY,)).fetchone()
    return json.loads(row[0]) if row else None


def set_target(conn, target: dict) -> None:
    """None removes the target."""
    if target is not None:
        if not isinstance(target, dict) or set(target) - set(CLASSES):
            raise ValueError("Choose from the listed classes")
        if any(type(v) not in (int, float) or not 0 <= v <= 100 for v in target.values()):
            raise ValueError("Each target must be between 0% and 100%")
        if not math.isclose(sum(target.values()), 100, abs_tol=0.01):
            raise ValueError("The targets must total 100%%, not %g%%" % sum(target.values()))
    with conn:
        if target is None:
            conn.execute("DELETE FROM settings WHERE key = ?", (_KEY,))
        else:
            conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (_KEY, json.dumps(target)))


def compare(conn) -> list:
    target = get_target(conn)
    if not target:
        return []
    summary = summarise(conn)
    actual = {c["class"]: c for c in summary["classes"]}
    rows = []
    for name in CLASSES:
        have = actual.get(name, {"pence": 0, "percent": 0.0})
        want = target.get(name, 0)
        if have["pence"] or want:
            rows.append({"class": name, "percent": have["percent"], "target_percent": want,
                         "diff_pence": have["pence"] - round(want * summary["total_pence"] / 100)})
    return rows
