"""Your pay, what is left of it each month, and where that goes in the projections."""
import json

from . import assumptions, debt, isa, pension, settings, tax
from .accounts import list_accounts
from .validate import require

KEY = "income_plan"
_AMOUNTS = ("salary_pence", "bonus_pence", "spending_monthly_pence")
_PERCENTS = ("pension_percent", "employer_percent")
LOANS = ("plan", "postgraduate")


def get_plan(conn):
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (KEY,)).fetchone()
    return json.loads(row[0]) if row else None


def _store(conn, plan: dict) -> None:
    with conn:
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (KEY, json.dumps(plan)))


def _is_number(value) -> bool:
    return type(value) in (int, float)  # a bool is not a number here


def set_plan(conn, salary_pence: int, bonus_pence: int = 0, spending_monthly_pence: int = 0,
             pension_percent: float = 0, employer_percent: float = 0,
             pension_type: str = "salary_sacrifice", region: str = "england", loan_plan: str = None,
             postgraduate: bool = False, pension_account_id: int = None, leftover_account_id: int = None,
             pay_rise_percent: float = None, loan_balances: dict = None) -> None:
    plan = {"salary_pence": salary_pence, "bonus_pence": bonus_pence,
            "spending_monthly_pence": spending_monthly_pence, "pension_percent": pension_percent,
            "employer_percent": employer_percent, "pension_type": pension_type, "region": region,
            "loan_plan": loan_plan, "postgraduate": postgraduate, "pension_account_id": pension_account_id,
            "leftover_account_id": leftover_account_id, "pay_rise_percent": pay_rise_percent,
            "loan_balances": _check_loans(loan_balances or {})}
    if any(plan[key] < 0 for key in _AMOUNTS):
        raise ValueError("Amounts cannot be negative")
    if not all(_is_number(plan[key]) and 0 <= plan[key] <= 100 for key in _PERCENTS):
        raise ValueError("Pension percentages must be between 0% and 100%")
    if pay_rise_percent is not None and not (_is_number(pay_rise_percent) and 0 <= pay_rise_percent <= 20):
        raise ValueError("The pay rise must be between 0% and 20%, or empty")
    if pension_type not in tax.PENSION_TYPES:
        raise ValueError("Choose how your pension is paid")
    if region not in tax.REGIONS:
        raise ValueError("Choose where you live")
    if loan_plan is not None and loan_plan not in tax.LOANS:
        raise ValueError("Choose a student loan plan")
    if type(postgraduate) is not bool:
        raise ValueError("Say whether you have a postgraduate loan")
    if pension_account_id is not None and require(conn, "accounts", pension_account_id)["type"] != "pension":
        raise ValueError("Choose a pension account for your pension")
    if leftover_account_id is not None and not _can_save_into(
            require(conn, "accounts", leftover_account_id)["type"]):
        raise ValueError("Choose a savings, investment or pension account for what is left over")
    before = get_plan(conn)
    _store(conn, dict(plan, enabled=before["enabled"] if before else True))


def _check_loans(balances: dict) -> dict:
    """{"plan" or "postgraduate": {"balance_pence", "interest_percent", "written_off"}}, for those known."""
    for name, loan in balances.items():
        if name not in LOANS or loan["balance_pence"] < 0:
            raise ValueError("Loan balances cannot be negative")
        if not (_is_number(loan["interest_percent"]) and 0 <= loan["interest_percent"] <= 20):
            raise ValueError("Student loan interest must be between 0% and 20%")
        if loan["written_off"] is not None and not (
                type(loan["written_off"]) is int and 2000 <= loan["written_off"] <= 2100):
            raise ValueError("Enter the year a loan is written off, such as 2050")
    return balances


def set_spending(conn, monthly_pence: int) -> None:
    plan = get_plan(conn)
    if plan is None:
        raise ValueError("Add your income first")
    if monthly_pence < 0:
        raise ValueError("Amounts cannot be negative")
    _store(conn, dict(plan, spending_monthly_pence=monthly_pence))


def set_enabled(conn, enabled: bool) -> None:
    plan = get_plan(conn)
    if plan is None:
        raise ValueError("Add your income first")
    if type(enabled) is not bool:
        raise ValueError("Say whether to include your income")
    _store(conn, dict(plan, enabled=enabled))


def _can_save_into(kind: str) -> bool:
    return kind not in debt.LIABILITY_TYPES and kind != "property"


def _live(accounts: list, account_id, allowed) -> dict:
    """The chosen account, unless it has been deleted or changed to another type since."""
    return next((a for a in accounts if a["id"] == account_id and allowed(a["type"])), None)


def _commitments(conn, accounts: list, pension_account) -> list:
    """What already goes into accounts each month, from take-home pay.

    Your own pension comes out of your pay instead, and an employer's money was never yours to spend.
    `months` is when a debt clears and its payment stops, or None.
    """
    found = []
    for account in accounts:
        months = None
        if account["is_liability"]:
            terms = account["terms"]
            pence = terms["monthly_payment_pence"] if terms and account["current_pence"] > 0 else 0
            if pence:
                months = debt.payoff(account["current_pence"], terms["apr"], pence)["months"]
        elif pension_account and account["id"] == pension_account["id"]:
            continue
        else:
            pence = assumptions.own_monthly_pence(conn, account["id"])
        if pence:
            found.append({"account_id": account["id"], "name": account["name"], "type": account["type"],
                          "monthly_pence": pence, "months": months})
    return found


def _tax_year(today: str) -> int:
    return int(isa.tax_year_label(today)[:4])


def _pay(plan: dict, growth: float = 1.0, bonus: bool = True, **year) -> dict:
    return tax.take_home(
        round(plan["salary_pence"] * growth), round(plan["bonus_pence"] * growth) if bonus else 0,
        plan["pension_percent"], plan["pension_type"], plan["region"], plan["loan_plan"],
        plan["postgraduate"], **year)


def _repay(loan: dict, yearly_pence: int, tax_year: int) -> int:
    """What this year's repayments really come to. Changes the balance."""
    if loan["written_off"] is not None and tax_year >= loan["written_off"]:
        loan["balance_pence"] = 0
        loan["ended"] = loan["ended"] or "written_off"
    paid = 0.0
    for _ in range(12):
        balance = loan["balance_pence"] * (1 + loan["interest_percent"] / 1200)
        repayment = min(balance, yearly_pence / 12)
        loan["balance_pence"] = balance - repayment
        paid += repayment
    if loan["balance_pence"] < 1:
        loan["ended"] = loan["ended"] or "repaid"
    return round(paid)


def _years(plan: dict, commitments: list, count: int, today: str, inflation: float) -> list:
    """Average monthly figures for each year from today, before any is held at zero.

    Without a pay rise, pay and spending stay as they are now, like every other monthly figure.
    """
    rise = plan["pay_rise_percent"]
    result = []
    pay = None
    loans = {name: dict(loan, ended=None) for name, loan in plan.get("loan_balances", {}).items()}
    for n in range(count):
        growth = 1.0 if rise is None else (1 + rise / 100) ** n
        if rise is not None:
            year = max(tax.BASE_YEAR, _tax_year(today)) + n
            pay = _pay(plan, growth, tax_year=year, inflation=inflation)
        elif pay is None:
            pay = _pay(plan)
        this_year = pay
        for name, loan in loans.items():
            due = pay["loans_pence"].get(name, 0)
            paid = min(due, _repay(loan, due, max(tax.BASE_YEAR, _tax_year(today)) + n))
            this_year = dict(this_year, loan_pence=this_year["loan_pence"] - due + paid,
                             take_home_pence=this_year["take_home_pence"] + due - paid)
        spending = plan["spending_monthly_pence"] * (1.0 if rise is None else (1 + inflation) ** n)
        committed = sum(c["monthly_pence"] for c in commitments if c["months"] is None or c["months"] > 12 * n)
        employer = plan["salary_pence"] * growth * plan["employer_percent"] / 100
        result.append({
            "pay": this_year, "take_home_monthly_pence": round(this_year["take_home_pence"] / 12),
            "loans_ended": {name: loan["ended"] for name, loan in loans.items() if loan["ended"]},
            "spending_monthly_pence": round(spending), "committed_monthly_pence": committed,
            "own_pension_monthly_pence": round(pay["pension_saved_pence"] / 12),
            "employer_monthly_pence": round(employer / 12)})
        last = result[-1]
        last["leftover_monthly_pence"] = (
            last["take_home_monthly_pence"] - last["spending_monthly_pence"] - committed)
    return result


def _added(ahead: list) -> list:
    """What is left over that projections may add each month, by year.

    Overspending now adds nothing at all: a later surplus would ignore the shortfall before it.
    """
    left = [y["leftover_monthly_pence"] for y in ahead]
    return [0] * len(left) if left[0] < 0 else [max(0, pence) for pence in left]


def _loan_ends(conn, plan: dict, today: str) -> dict:
    """{loan: {"years", "how"}} for each with a balance, or None if not within 60 years."""
    years = _years(plan, [], 60, today, settings.get(conn)["inflation"] / 100) if plan.get("loan_balances") else []
    ends = {}
    for name in plan.get("loan_balances", {}):
        n = next((n for n, year in enumerate(years) if name in year["loans_ended"]), None)
        ends[name] = None if n is None else {"years": n, "how": years[n]["loans_ended"][name]}
    return ends


def _setup(conn, plan: dict) -> tuple:
    accounts = list_accounts(conn)
    pension_account = _live(accounts, plan["pension_account_id"], lambda kind: kind == "pension")
    into = _live(accounts, plan["leftover_account_id"], _can_save_into)
    return pension_account, into, _commitments(conn, accounts, pension_account)


def monthly_by_year(conn, account_ids: list, years: int, today: str) -> dict:
    """{account id: [pence a month in each year from now]}, for every account's projection.

    With no income saved, or with it switched off, these are the accounts' own figures.
    """
    count = max(1, years)
    result = {i: [assumptions.total_monthly_pence(conn, i)] * count for i in account_ids}
    plan = get_plan(conn)
    if not plan or not plan["enabled"]:
        return result
    pension_account, into, commitments = _setup(conn, plan)
    ahead = _years(plan, commitments, count, today, settings.get(conn)["inflation"] / 100)
    if pension_account and pension_account["id"] in result:
        result[pension_account["id"]] = [
            y["own_pension_monthly_pence"] + y["employer_monthly_pence"] for y in ahead]
    if into and into["id"] in result:
        result[into["id"]] = [paid + left for paid, left in zip(result[into["id"]], _added(ahead))]
    return result


def affected(conn) -> set:
    """Accounts whose projected monthly amount currently comes from here."""
    plan = get_plan(conn)
    if not plan or not plan["enabled"]:
        return set()
    return {account["id"] for account in _setup(conn, plan)[:2] if account}


def summary(conn, today: str, years: int = 20) -> dict:
    """The figures behind the Income page, looking `years` ahead for overspending."""
    current = {"tax_year": isa.tax_year_label("%d-04-06" % tax.BASE_YEAR),
               "rates_outdated": _tax_year(today) > tax.BASE_YEAR}
    plan = get_plan(conn)
    if not plan:
        return dict(current, configured=False)
    pension_account, into, commitments = _setup(conn, plan)
    ahead = _years(plan, commitments, max(1, years), today, settings.get(conn)["inflation"] / 100)
    now = ahead[0]
    left = now["leftover_monthly_pence"]
    pension_yearly = 12 * (now["own_pension_monthly_pence"] + now["employer_monthly_pence"])
    isa_yearly = 12 * (sum(c["monthly_pence"] for c in commitments if c["type"] in isa.ISA_TYPES)
                       + (max(0, left) if into and into["type"] in isa.ISA_TYPES else 0))
    return dict(
        current, configured=True, plan=plan, now=now, commitments=commitments,
        normal_month_pence=round(_pay(plan, bonus=False)["take_home_pence"] / 12),
        pension_account=pension_account and {
            "id": pension_account["id"], "name": pension_account["name"],
            "replaced_monthly_pence": assumptions.total_monthly_pence(conn, pension_account["id"])},
        leftover_account=into and {"id": into["id"], "name": into["name"]},
        # Only worth saying when this year is fine; otherwise the warning is about now.
        overspend_in_years=next((n for n, y in enumerate(ahead) if y["leftover_monthly_pence"] < 0), None),
        leftover_by_year=_added(ahead) if plan["pay_rise_percent"] is not None or plan.get("loan_balances") else None,
        loan_ends=_loan_ends(conn, plan, today),
        over_pension_allowance=pension_yearly > settings.get(conn)["pension_annual_allowance_pence"],
        over_isa_allowance=isa_yearly > isa.ALLOWANCE_PENCE)
