"""Every account projected together. Assumptions, not forecasts."""
import datetime

from . import assumptions, debt, drawdown, events, income, isa, settings
from .accounts import list_accounts
from .projection import MAX_INFLATION, MAX_RATE, MAX_YEARS, MIN_RATE

INVESTED_TYPES = {"stocks_isa", "lifetime_isa", "pension", "stock_plan", "other_holding"}
# This app's idea of poor and good markets: growth this much lower or higher every year...
MARKET_SHIFT = 0.02
MARKET_CRASH = 0.30  # ...and in poor ones, a fall this big on the day you retire


def _paid(assets: list, saving: int, by_year: dict, extra: dict, flows: dict, stop, away: set,
          bonus_months) -> dict:
    """{account id: [paid in each month]}, with the government's Lifetime ISA bonus."""
    paid = {a["id"]: [0.0] * saving for a in assets}
    lifetime = [a["id"] for a in assets if a["type"] == "lifetime_isa"]
    for index in range(saving):
        month = index + 1
        if month in away or (stop is not None and month > stop):
            continue
        for i, amounts in paid.items():
            amounts[index] = by_year[i][index // 12] + extra.get(i, 0) + sum(
                pence for first, last, pence in flows.get(i, ()) if first <= month and (last is None or month <= last))
        room = isa.LIFETIME_ALLOWANCE_PENCE / 12
        for i in lifetime:
            if bonus_months is None or month <= bonus_months:
                earning = min(paid[i][index], room)
                room -= earning
                paid[i][index] += earning * isa.LIFETIME_BONUS
    return paid


def asset_values(conn, assets: list, months: int, rate_shift: float = 0.0, extra_monthly: dict = None,
                 stop_month: int = None, drawing: dict = None, market: str = None, flows: dict = None) -> tuple:
    """({account id: balance each month}, what happens after retiring or None, {event: pence it was short}).

    `drawing` comes from retirement.drawing. From its start month nothing is paid in, and spending and
    tax come out of everything but property. `market` is None, "poor" or "good". `flows` has more to pay
    in for some months: {account id: [(first month, last month or None, pence)]}.
    """
    today = datetime.date.today().isoformat()
    saving = min(months, drawing["start_month"]) if drawing else months
    inflation = drawing["terms"]["inflation"] if drawing else settings.get(conn)["inflation"] / 100
    changes, away = events.schedule(conn, today, saving, inflation)
    paid_in = income.monthly_by_year(conn, [a["id"] for a in assets], -(-saving // 12), today)
    paid = _paid(assets, saving, paid_in, extra_monthly or {}, flows or {}, stop_month, away,
                 drawing["bonus_months"] if drawing else None)
    values, rates, short = {}, {}, {}
    for account in assets:
        rate = assumptions.get(conn, account["id"])["annual_rate"] + rate_shift
        if account["type"] in INVESTED_TYPES:
            rate += {None: 0.0, "poor": -MARKET_SHIFT, "good": MARKET_SHIFT}[market]
        rates[account["id"]] = rate = min(MAX_RATE, max(MIN_RATE, rate))
        due = changes.get(account["id"], {})
        balance = float(account["current_pence"])
        series = [round(balance)]
        for month, pence in enumerate(paid[account["id"]], 1):
            balance = balance * (1 + rate / 12) + pence
            if month in due:
                balance = drawdown.apply_changes(balance, due[month], short)
            series.append(round(balance))
        values[account["id"]] = series
    if not drawing or saving < drawing["start_month"]:
        return values, None, short

    rest = months - saving
    spent = [a for a in assets if a["type"] in drawdown.LIQUID_TYPES]
    fall = 1 - MARKET_CRASH if market == "poor" else 1
    outcome = drawdown.simulate(
        [{"balance_pence": values[a["id"]][-1] * (fall if a["type"] in INVESTED_TYPES else 1),
          "rate": rates[a["id"]], "pension": a["type"] == "pension",
          "open_month": drawing["open_months"].get(a["type"], 0)} for a in spent],
        rest, start_month=saving, **drawing["terms"],
        changes=[{month - saving: due for month, due in changes.get(a["id"], {}).items() if month > saving}
                 for a in spent])
    for account, later in zip(spent, outcome.pop("values")):
        values[account["id"]] += later[1:]
    for name, pence in outcome.pop("short").items():
        short[name] = short.get(name, 0) + pence
    for account in assets:
        if account not in spent:
            balance = float(values[account["id"]][-1])
            for _ in range(rest):
                balance *= 1 + rates[account["id"]] / 12
                values[account["id"]].append(round(balance))
    return values, outcome, short


def shortfalls(short: dict) -> list:
    return [{"name": name, "short_pence": round(pence)} for name, pence in short.items() if pence >= 1]


def project_portfolio(conn, years: int, inflation: float = 0.0, rate_shift: float = 0.0,
                      extra_monthly: dict = None, stop_contributions_after_years: float = None,
                      drawing: dict = None, market: str = None) -> dict:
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

    owned, retired, short = asset_values(conn, [a for a in accounts if not a["is_liability"]], months, rate_shift,
                                         extra_monthly, stop, drawing, market)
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
    return {**out, "short_events": shortfalls(short), "months": series, "start_pence": series[0]["net_pence"], "end_pence": series[-1]["net_pence"],
            "by_type_end": {kind: real(pence, months) for kind, pence in by_type_end.items()}}
