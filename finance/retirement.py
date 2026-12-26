"""When the money runs out. A rough model in today's money, not advice."""
import datetime
import json

from . import drawdown, income, isa, settings
from .accounts import list_accounts
from .portfolio import MARKET_CRASH, MARKET_SHIFT, asset_values, shortfalls
from .validate import check_date, whole_months

_KEY = "retirement_plan"
_WITHDRAWAL_RATE = 0.04  # shown as an illustration only


def get_plan(conn):
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (_KEY,)).fetchone()
    # Plans saved before 1.4.0 have no other pension.
    return dict({"other_pension_annual_pence": 0, "other_pension_age": 65}, **json.loads(row[0])) if row else None


def set_plan(conn, date_of_birth: str, retire_age: int, annual_spending_pence: int,
             state_pension_annual_pence: int = 0, state_pension_age: int = 67,
             plan_to_age: int = 95, other_pension_annual_pence: int = 0,
             other_pension_age: int = 65) -> None:
    today = datetime.date.today().isoformat()
    if check_date(date_of_birth) >= today or whole_months(date_of_birth, today) > 120 * 12:
        raise ValueError("Enter your date of birth")
    if not 40 <= retire_age <= 80:
        raise ValueError("Retirement age must be between 40 and 80")
    if not retire_age < plan_to_age <= 120:
        raise ValueError("Plan to an age after you retire, up to 120")
    if not 50 <= state_pension_age <= 100:
        raise ValueError("State pension age must be between 50 and 100")
    if not 50 <= other_pension_age <= 100:
        raise ValueError("Final salary pension age must be between 50 and 100")
    if min(annual_spending_pence, state_pension_annual_pence, other_pension_annual_pence) < 0:
        raise ValueError("Amounts cannot be negative")
    plan = {"date_of_birth": date_of_birth, "retire_age": retire_age,
            "annual_spending_pence": annual_spending_pence,
            "state_pension_annual_pence": state_pension_annual_pence,
            "state_pension_age": state_pension_age, "plan_to_age": plan_to_age,
            "other_pension_annual_pence": other_pension_annual_pence, "other_pension_age": other_pension_age}
    with conn:
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (_KEY, json.dumps(plan)))


def _months_to_go(plan: dict, today: str) -> int:
    wait = max(0, plan["retire_age"] * 12 - whole_months(plan["date_of_birth"], today))
    return min(wait, 60 * 12)  # as far as the projection goes


def months_to_retirement(conn, today: str):
    """None without a plan. From then projections pay nothing in and take spending out."""
    plan = get_plan(conn)
    return _months_to_go(plan, today) if plan else None


def _pension_age(plan, today: str) -> int:
    born = plan["date_of_birth"]
    return drawdown.pension_age(born, max(today, f"{int(born[:4]) + plan['retire_age']}{born[4:]}"))


def drawing(conn, today: str, inflation: float = None, plan: dict = None):
    """What projections need to know about life after retiring, or None without a plan."""
    plan = plan or get_plan(conn)
    if not plan:
        return None
    if inflation is None:
        inflation = settings.get(conn)["inflation"] / 100
    wait = _months_to_go(plan, today)
    start = whole_months(plan["date_of_birth"], today) + wait  # age in months on the day of retiring
    pay = income.get_plan(conn)

    def after(age):
        return max(0, age * 12 - start)
    now = start - wait
    return {"start_month": wait,
            "bonus_months": max(0, isa.LIFETIME_BONUS_UNTIL_AGE * 12 - now),
            "open_months": {"pension": after(_pension_age(plan, today)),
                            "lifetime_isa": after(drawdown.LIFETIME_ISA_AGE)},
            "terms": {"spending_pence": plan["annual_spending_pence"],
                      "state_pension_pence": plan["state_pension_annual_pence"],
                      "state_pension_month": after(plan["state_pension_age"]), "inflation": inflation,
                      "other_pension_pence": plan["other_pension_annual_pence"],
                      "other_pension_month": after(plan["other_pension_age"]),
                      "region": pay["region"] if pay else "england",
                      "tax_year": int(isa.tax_year_label(today)[:4])}}


def run(conn, today: str, inflation: float) -> dict:
    plan = get_plan(conn)
    if not plan:
        return {"configured": False}
    result = outlook(conn, today, inflation, plan)
    del result["ahead"]
    return dict(result, configured=True)


def outlook(conn, today: str, inflation: float, plan: dict, rate_shift: float = 0.0,
            extra_monthly: dict = None, market: str = None, flows: dict = None) -> dict:
    """How this plan turns out. `series` starts at retirement, and `ahead` today."""
    terms = drawing(conn, today, inflation, plan)
    wait = terms["start_month"]
    now = whole_months(plan["date_of_birth"], today)  # age in months
    start = now + wait
    months = max(0, plan["plan_to_age"] * 12 - start)

    def real(pence, month):
        return round(pence / (1 + inflation) ** (month / 12))

    def age(month):
        return None if month is None else round((start + month) / 12, 1)

    assets = [a for a in list_accounts(conn) if a["type"] in drawdown.LIQUID_TYPES]
    values, outcome, short = asset_values(conn, assets, wait + months, rate_shift, extra_monthly,
                                          drawing=terms, market=market, flows=flows)
    totals = [sum(balances) for balances in zip(*values.values())] or [0] * (wait + months + 1)
    pot = totals[wait]
    ahead = [{"age": round((now + month) / 12, 4), "balance_today_pence": real(max(0, total), month)}
             for month, total in enumerate(totals)]
    depleted, gap = outcome["depleted_month"], outcome["gap_from_month"]
    return {
        "months_to_retirement": wait, "pot_at_retirement_pence": pot,
        "pot_at_retirement_today_pence": real(pot, wait),
        "depleted_age": age(depleted),
        "gap_from_age": age(gap), "gap_to_age": age(outcome["gap_to_month"]),
        "tax_today_pence": outcome["tax_today_pence"], "region": terms["terms"]["region"],
        "pension_age": _pension_age(plan, today),
        "lasts_to_plan_age": gap is None and (depleted is None or depleted >= months),
        "series": ahead[wait:], "ahead": ahead, "short_events": shortfalls(short),
        "state_pension_start_age": plan["state_pension_age"],
        "sustainable_income_today_pence": round(max(0, real(pot, wait)) * _WITHDRAWAL_RATE),
    }


def yearly(ahead: list) -> list:
    """A point a year, and the last, is plenty for a chart."""
    return ahead[:-1][::12] + ahead[-1:]


def markets(conn, today: str, inflation: float, plan: dict, rate_shift: float = 0.0, extra_monthly: dict = None,
            flows: dict = None, kinds: tuple = ("poor", "good")) -> dict:
    """The same plan if investments do worse or better."""
    result = {"shift_percent": MARKET_SHIFT * 100, "crash_percent": MARKET_CRASH * 100}
    for kind in kinds:
        found = outlook(conn, today, inflation, plan, rate_shift, extra_monthly, kind, flows)
        result[kind] = {key: found[key] for key in (
            "depleted_age", "gap_from_age", "gap_to_age", "lasts_to_plan_age")}
        result[kind].update(points=yearly(found["ahead"]),
                            left_today_pence=found["ahead"][-1]["balance_today_pence"])
    return result
