"""Saved what-ifs, compared with the retirement plan. Assumptions, not forecasts.

Each one holds only what is different, so it follows the plan, balances and income as they change.
"""
from . import debt, drawdown, retirement, saved, settings
from .accounts import list_accounts
from .validate import clean_name

KEY = "scenarios"
MOST = 4  # beside the plan itself, as many as can be read side by side
MAX_SHIFT = 10


def _savable(conn) -> dict:
    return {a["id"]: a["name"] for a in list_accounts(conn) if a["type"] in drawdown.LIQUID_TYPES}


def _repaid(conn) -> dict:
    """Debts with a saved payment, which are the ones that can be overpaid."""
    return {a["id"]: a for a in list_accounts(conn) if a["is_liability"] and a["current_pence"] > 0
            and a["terms"] and a["terms"]["monthly_payment_pence"]}


def _check(conn, name, retire_age=None, annual_spending_pence=None, extra_monthly_pence=0, account_id=None,
           rate_shift=0, then_account_id=None) -> dict:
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
    overpaying = account_id in _repaid(conn)
    if not extra_monthly_pence:
        account_id = None
    elif not overpaying and account_id not in _savable(conn):
        raise ValueError("Choose an account for the extra saving")
    if not extra_monthly_pence or not overpaying:
        then_account_id = None
    elif then_account_id not in _savable(conn):
        raise ValueError("Choose where the money goes once the debt is paid off")
    if retire_age is None and annual_spending_pence is None and not extra_monthly_pence and not rate_shift:
        raise ValueError("Change at least one thing from your plan")
    return {"name": name, "retire_age": retire_age, "annual_spending_pence": annual_spending_pence,
            "extra_monthly_pence": extra_monthly_pence, "account_id": account_id, "rate_shift": rate_shift,
            "then_account_id": then_account_id}


def create(conn, *values, **changes) -> int:
    """What is left out, or None, stays the same as the plan."""
    return saved.add(conn, KEY, _check(conn, *values, **changes), MOST, "scenarios")


def update(conn, scenario_id: int, *values, **changes) -> None:
    saved.change(conn, KEY, scenario_id, _check(conn, *values, **changes))


def delete(conn, scenario_id: int) -> None:
    saved.delete(conn, KEY, scenario_id)


def restore(conn, scenario_id: int) -> None:
    saved.restore(conn, KEY, scenario_id, MOST, "scenarios")


def _freed(account: dict, extra: int) -> list:
    """What an overpaid debt frees up once it clears, as portfolio flows.

    The overpayment itself carries on. The normal payment does too, but only until the debt would have
    cleared anyway, since from then on the plan it is compared with has that money as well.
    """
    terms = account["terms"]
    payment = terms["monthly_payment_pence"]
    early = debt.payoff(account["current_pence"], terms["apr"], payment, extra)["months"]
    if early is None:
        return []
    return [(early + 1, None, extra),
            (early + 1, debt.payoff(account["current_pence"], terms["apr"], payment)["months"], payment)]


def _owed(conn, month: int, extra: dict) -> int:
    """Every debt at that month. Ones with no payment saved are held flat, as on the Portfolio page."""
    repaid, total = _repaid(conn), 0
    for account in list_accounts(conn):
        if account["id"] in repaid:
            series = debt.payoff(account["current_pence"], account["terms"]["apr"],
                                 account["terms"]["monthly_payment_pence"], extra.get(account["id"], 0))["series"]
            total += series[min(month, len(series) - 1)]["balance_pence"]
        elif account["is_liability"]:
            total += account["current_pence"]
    return total


def _outcome(conn, today: str, inflation: float, plan: dict, entry: dict = None) -> dict:
    entry = entry or {"account_id": None, "extra_monthly_pence": 0, "rate_shift": 0}
    into, extra = entry["account_id"], entry["extra_monthly_pence"]
    debts = _repaid(conn)
    flows = {entry["then_account_id"]: _freed(debts[into], extra)} if into in debts else None
    saving = {into: extra} if into and into not in debts else None
    shift = entry["rate_shift"] / 100
    result = retirement.outlook(conn, today, inflation, plan, shift, saving, flows=flows)
    shown = {key: result[key] for key in (
        "months_to_retirement", "pot_at_retirement_today_pence", "depleted_age", "gap_from_age", "gap_to_age",
        "tax_today_pence", "lasts_to_plan_age")}
    wait = result["months_to_retirement"]
    owed = round(_owed(conn, wait, {into: extra} if into in debts else {}) / (1 + inflation) ** (wait / 12))
    poor = retirement.markets(conn, today, inflation, plan, shift, saving, flows, ("poor",))["poor"]
    del poor["points"]
    return dict(shown, retire_age=plan["retire_age"], annual_spending_pence=plan["annual_spending_pence"],
                left_today_pence=result["ahead"][-1]["balance_today_pence"], owed_today_pence=owed, poor=poor,
                points=retirement.yearly(result["ahead"]))


def compare(conn, today: str) -> dict:
    """The plan and every saved scenario, in today's money."""
    plan = retirement.get_plan(conn)
    if not plan:
        return {"configured": False}
    inflation = settings.get(conn)["inflation"] / 100
    savable, debts = _savable(conn), _repaid(conn)
    names = {**savable, **{i: account["name"] for i, account in debts.items()}}
    compared = []
    for entry in saved.live(conn, KEY):
        entry = dict({"then_account_id": None}, **entry)  # new in 1.4.0
        changed = dict(plan)
        for key in ("retire_age", "annual_spending_pence"):
            if entry[key] is not None:
                changed[key] = entry[key]
        # The plan or the accounts can change after a scenario is saved.
        if changed["retire_age"] >= plan["plan_to_age"]:
            outcome, problem = None, "It retires at or after age %d, where your plan now ends." % plan["plan_to_age"]
        elif entry["account_id"] and entry["account_id"] not in names:
            outcome, problem = None, "The account it saves into is no longer there."
        elif entry["account_id"] in debts and entry["then_account_id"] not in savable:
            outcome, problem = None, "Choose again where the money goes once the debt is paid off."
        else:
            outcome, problem = _outcome(conn, today, inflation, changed, entry), None
        compared.append({"settings": dict(entry, account_name=names.get(entry["account_id"]),
                                          overpaying=entry["account_id"] in debts,
                                          then_account_name=savable.get(entry["then_account_id"])),
                         "outcome": outcome, "problem": problem})
    return {"configured": True, "plan_to_age": plan["plan_to_age"], "most": MOST,
            "current": _outcome(conn, today, inflation, plan), "scenarios": compared,
            "accounts": [{"id": i, "name": name} for i, name in savable.items()],
            "debts": [{"id": i, "name": account["name"]} for i, account in debts.items()]}
