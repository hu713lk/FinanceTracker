"""When the money runs out. A rough model in today's money, not advice."""
import datetime
import json

from . import assumptions
from .accounts import list_accounts
from .defaults import DEFAULT_RATES
from .portfolio import project_portfolio
from .validate import check_date, whole_months

LIQUID_TYPES = {"current_savings", "cash_isa", "stocks_isa", "lifetime_isa", "pension", "stock_plan",
                "other_holding"}
_KEY = "retirement_plan"
_WITHDRAWAL_RATE = 0.04  # shown as an illustration only


def drawdown(start_pot_pence: int, annual_rate: float, annual_spending_today_pence: int,
             state_pension_today_pence: int, state_pension_start_month: int, inflation: float,
             months: int, start_offset_months: int = 0) -> dict:
    balance = float(max(0, start_pot_pence))
    series = [{"month": 0, "balance_pence": round(balance)}]
    depleted = None
    for month in range(1, months + 1):
        pension = state_pension_today_pence if month >= state_pension_start_month else 0
        need = max(0, annual_spending_today_pence - pension) / 12
        withdrawal = need * (1 + inflation) ** ((start_offset_months + month) / 12)
        balance = balance * (1 + annual_rate / 12) - withdrawal
        if balance < 0.5:  # less than a penny is nothing
            balance = 0.0
            if withdrawal and depleted is None:
                depleted = month
        series.append({"month": month, "balance_pence": round(balance)})
    return {"series": series, "depleted_month": depleted}


def blended_rate(conn, types: set) -> float:
    total = weighted = 0
    for account in list_accounts(conn):
        if account["type"] in types and account["current_pence"] > 0:
            total += account["current_pence"]
            weighted += account["current_pence"] * assumptions.get(conn, account["id"])["annual_rate"]
    return weighted / total if total else DEFAULT_RATES["pension"]


def get_plan(conn):
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (_KEY,)).fetchone()
    return json.loads(row[0]) if row else None


def set_plan(conn, date_of_birth: str, retire_age: int, annual_spending_pence: int,
             state_pension_annual_pence: int = 0, state_pension_age: int = 67,
             plan_to_age: int = 95) -> None:
    today = datetime.date.today().isoformat()
    if check_date(date_of_birth) >= today or whole_months(date_of_birth, today) > 120 * 12:
        raise ValueError("Enter your date of birth")
    if not 40 <= retire_age <= 80:
        raise ValueError("Retirement age must be between 40 and 80")
    if not retire_age < plan_to_age <= 120:
        raise ValueError("Plan to an age after you retire, up to 120")
    if not 50 <= state_pension_age <= 100:
        raise ValueError("State pension age must be between 50 and 100")
    if annual_spending_pence < 0 or state_pension_annual_pence < 0:
        raise ValueError("Amounts cannot be negative")
    plan = {"date_of_birth": date_of_birth, "retire_age": retire_age,
            "annual_spending_pence": annual_spending_pence,
            "state_pension_annual_pence": state_pension_annual_pence,
            "state_pension_age": state_pension_age, "plan_to_age": plan_to_age}
    with conn:
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (_KEY, json.dumps(plan)))


def _months_to_go(plan: dict, today: str) -> int:
    wait = max(0, plan["retire_age"] * 12 - whole_months(plan["date_of_birth"], today))
    return min(wait, 60 * 12)  # as far as the projection goes


def months_to_retirement(conn, today: str):
    """None without a plan. Nothing is paid in after this, in any projection."""
    plan = get_plan(conn)
    return _months_to_go(plan, today) if plan else None


def paying_years(conn, today: str, chosen: float = None):
    """Years of paying in: until retiring, or a chosen time if that is sooner. None means always."""
    months = months_to_retirement(conn, today)
    if months is None:
        return chosen
    return months / 12 if chosen is None else min(chosen, months / 12)


def run(conn, today: str, inflation: float) -> dict:
    plan = get_plan(conn)
    if not plan:
        return {"configured": False}
    age = whole_months(plan["date_of_birth"], today)
    wait = _months_to_go(plan, today)
    start = age + wait         # age in months on the day of retiring

    def real(pence, month):
        return round(pence / (1 + inflation) ** (month / 12))

    pot = project_portfolio(conn, -(-wait // 12), stop_contributions_after_years=wait / 12,
                            include_types=LIQUID_TYPES)["months"][wait]["net_pence"]
    result = drawdown(
        pot, blended_rate(conn, LIQUID_TYPES), plan["annual_spending_pence"],
        plan["state_pension_annual_pence"], max(0, plan["state_pension_age"] * 12 - start), inflation,
        max(0, plan["plan_to_age"] * 12 - start), start_offset_months=wait)
    depleted = result["depleted_month"]
    return {
        "configured": True, "months_to_retirement": wait, "pot_at_retirement_pence": pot,
        "pot_at_retirement_today_pence": real(pot, wait),
        "depleted_age": None if depleted is None else round((start + depleted) / 12, 1),
        "lasts_to_plan_age": depleted is None or depleted >= len(result["series"]) - 1,
        "series": [{"age": round((start + p["month"]) / 12, 4),
                    "balance_today_pence": real(p["balance_pence"], wait + p["month"])}
                   for p in result["series"]],
        "state_pension_start_age": plan["state_pension_age"],
        "sustainable_income_today_pence": round(max(0, real(pot, wait)) * _WITHDRAWAL_RATE),
    }
