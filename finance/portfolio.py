"""Every account projected together. Assumptions, not forecasts."""
import datetime

from . import assumptions, debt, income
from .accounts import list_accounts
from .projection import MAX_INFLATION, MAX_RATE, MAX_YEARS, MIN_RATE, project


def project_portfolio(conn, years: int, inflation: float = 0.0, rate_shift: float = 0.0,
                      extra_monthly: dict = None, stop_contributions_after_years: float = None,
                      include_types: set = None) -> dict:
    if not -MAX_INFLATION <= inflation <= MAX_INFLATION:
        raise ValueError("Inflation must be between -50% and 50%")
    if not -1 <= rate_shift <= 1:  # also False for NaN
        raise ValueError("Rate change is out of range")
    months = max(0, min(years, MAX_YEARS)) * 12
    stop = None
    if stop_contributions_after_years is not None:
        if not 0 <= stop_contributions_after_years <= MAX_YEARS:
            raise ValueError("Stop contributions after between 0 and 60 years")
        stop = round(stop_contributions_after_years * 12)

    accounts = list_accounts(conn)
    if include_types is not None:  # just these assets, and no debts
        accounts = [a for a in accounts if not a["is_liability"] and a["type"] in include_types]
    extra_monthly = extra_monthly or {}
    # A saved payment of 0 means nobody knows it, so that debt is held flat.
    repaid = {a["id"] for a in accounts if a["is_liability"] and a["current_pence"] > 0
              and a["terms"] and a["terms"]["monthly_payment_pence"]}
    if set(extra_monthly) - repaid - {a["id"] for a in accounts if not a["is_liability"]}:
        raise ValueError("Choose an account for the extra saving")

    paid_in = income.monthly_by_year(conn, [a["id"] for a in accounts if not a["is_liability"]],
                                     months // 12, datetime.date.today().isoformat())
    totals = [0] * (months + 1)
    by_type_end = {}
    for account in accounts:
        if account["is_liability"]:
            values = [account["current_pence"]] * (months + 1)
            if account["id"] in repaid:
                terms = account["terms"]
                values = [point["balance_pence"] for point in debt.payoff(
                    account["current_pence"], terms["apr"], terms["monthly_payment_pence"],
                    extra_monthly.get(account["id"], 0))["series"]][:months + 1]
                values += values[-1:] * (months + 1 - len(values))
            sign = -1
        else:
            saved = assumptions.get(conn, account["id"])
            rate = min(MAX_RATE, max(MIN_RATE, saved["annual_rate"] + rate_shift))
            extra = extra_monthly.get(account["id"], 0)
            monthly = [pence + extra for pence in paid_in[account["id"]]]
            values = [point["balance_pence"] for point in project(
                account["current_pence"], rate, monthly, months // 12,
                stop_contributions_after_month=stop)]
            sign = 1
        totals = [total + sign * value for total, value in zip(totals, values)]
        by_type_end[account["type"]] = by_type_end.get(account["type"], 0) + values[-1]

    def real(pence, month):
        return round(pence / (1 + inflation) ** (month / 12)) if inflation > 0 else pence

    series = [{"month": month, "net_pence": real(total, month)} for month, total in enumerate(totals)]
    return {"months": series, "start_pence": series[0]["net_pence"], "end_pence": series[-1]["net_pence"],
            "by_type_end": {kind: real(pence, months) for kind, pence in by_type_end.items()}}
