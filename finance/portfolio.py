"""Every account projected together. Assumptions, not forecasts."""
import datetime

from . import assumptions, debt, drawdown, income
from .accounts import list_accounts
from .projection import MAX_INFLATION, MAX_RATE, MAX_YEARS, MIN_RATE, project


def asset_values(conn, assets: list, months: int, rate_shift: float = 0.0, extra_monthly: dict = None,
                 stop_month: int = None, drawing: dict = None) -> tuple:
    """({account id: balance each month}, what happens after retiring or None).

    `drawing` comes from retirement.drawing. From its start month nothing is paid in, and spending and
    tax come out of everything but property.
    """
    saving = min(months, drawing["start_month"]) if drawing else months
    paid_in = income.monthly_by_year(conn, [a["id"] for a in assets], -(-saving // 12),
                                     datetime.date.today().isoformat())
    values, rates = {}, {}
    for account in assets:
        saved = assumptions.get(conn, account["id"])["annual_rate"]
        rates[account["id"]] = rate = min(MAX_RATE, max(MIN_RATE, saved + rate_shift))
        extra = (extra_monthly or {}).get(account["id"], 0)
        points = project(account["current_pence"], rate, [pence + extra for pence in paid_in[account["id"]]],
                         -(-saving // 12), stop_contributions_after_month=stop_month)
        values[account["id"]] = [point["balance_pence"] for point in points[:saving + 1]]
    if not drawing or saving < drawing["start_month"]:
        return values, None

    rest = months - saving
    spent = [a for a in assets if a["type"] in drawdown.LIQUID_TYPES]
    outcome = drawdown.simulate(
        [{"balance_pence": values[a["id"]][-1], "rate": rates[a["id"]], "pension": a["type"] == "pension",
          "open_month": drawing["open_months"].get(a["type"], 0)} for a in spent],
        rest, start_month=saving, **drawing["terms"])
    for account, later in zip(spent, outcome.pop("values")):
        values[account["id"]] += later[1:]
    for account in assets:
        if account not in spent:
            points = project(values[account["id"]][-1], rates[account["id"]], 0, -(-rest // 12))
            values[account["id"]] += [point["balance_pence"] for point in points[1:rest + 1]]
    return values, outcome


def project_portfolio(conn, years: int, inflation: float = 0.0, rate_shift: float = 0.0,
                      extra_monthly: dict = None, stop_contributions_after_years: float = None,
                      drawing: dict = None) -> dict:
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
    extra_monthly = extra_monthly or {}
    # A saved payment of 0 means nobody knows it, so that debt is held flat.
    repaid = {a["id"] for a in accounts if a["is_liability"] and a["current_pence"] > 0
              and a["terms"] and a["terms"]["monthly_payment_pence"]}
    if set(extra_monthly) - repaid - {a["id"] for a in accounts if not a["is_liability"]}:
        raise ValueError("Choose an account for the extra saving")

    owned, retired = asset_values(conn, [a for a in accounts if not a["is_liability"]], months, rate_shift,
                                  extra_monthly, stop, drawing)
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
            values = owned[account["id"]]
            sign = 1
        totals = [total + sign * value for total, value in zip(totals, values)]
        by_type_end[account["type"]] = by_type_end.get(account["type"], 0) + values[-1]

    def real(pence, month):
        return round(pence / (1 + inflation) ** (month / 12)) if inflation > 0 else pence

    series = [{"month": month, "net_pence": real(total, month)} for month, total in enumerate(totals)]
    # Counted from today. Both are None if the money lasts as far as this looks.
    out = {key: retired[key] + drawing["start_month"] if retired and retired[key] is not None else None
           for key in ("depleted_month", "gap_from_month")}
    return {**out, "months": series, "start_pence": series[0]["net_pence"], "end_pence": series[-1]["net_pence"],
            "by_type_end": {kind: real(pence, months) for kind, pence in by_type_end.items()}}
