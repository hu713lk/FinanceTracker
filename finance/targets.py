"""Net worth goals, judged against the portfolio projection. Assumptions, not forecasts."""
import datetime

from . import retirement
from .accounts import list_accounts, net_worth
from .portfolio import project_portfolio
from .projection import MAX_YEARS
from .validate import check_date, clean_name, require, set_deleted, whole_months

MILESTONES = [pounds * 100 for pounds in
              (1_000, 5_000, 10_000, 25_000, 50_000, 100_000, 250_000, 500_000, 1_000_000)]
MAX_EXTRA_PENCE = 1_000_000 * 100


def create(conn, name: str, amount_pence: int, target_date: str) -> int:
    if amount_pence <= 0:
        raise ValueError("Enter a goal above zero")
    with conn:
        return conn.execute(
            "INSERT INTO targets (name, amount_pence, target_date) VALUES (?, ?, ?)",
            (clean_name(name), amount_pence, check_date(target_date))).lastrowid


def list(conn) -> "list[dict]":
    rows = conn.execute("SELECT id, name, amount_pence, target_date FROM targets "
                        "WHERE deleted_at IS NULL ORDER BY target_date, id")
    return [dict(row) for row in rows]


def delete(conn, target_id: int, today: str = None) -> None:
    set_deleted(conn, "targets", target_id, today or datetime.date.today().isoformat())


def restore(conn, target_id: int) -> None:
    set_deleted(conn, "targets", target_id, None)


def status(conn, target_id: int, today: str, inflation: float = 0.0) -> dict:
    target = require(conn, "targets", target_id)
    amount = target["amount_pence"]
    months_left = max(1, whole_months(today, target["target_date"]))
    month = min(months_left, MAX_YEARS * 12)
    paying = retirement.paying_years(conn, today)

    def projected(extra=None):
        result = project_portfolio(conn, -(-month // 12), inflation, extra_monthly=extra,
                                   stop_contributions_after_years=paying)
        return result["months"][month]["net_pence"]

    base = projected()
    result = {"months_left": months_left, "projected_pence": base,
              "gap_pence": max(0, amount - base), "on_track": base >= amount,
              "required_extra_monthly_pence": 0, "reachable": True}
    if base >= amount:
        return result

    # Extra saving goes into the largest asset account.
    assets = [a for a in list_accounts(conn) if not a["is_liability"] and a["type"] != "property"]
    if assets:
        into = max(assets, key=lambda a: a["current_pence"])["id"]
    if not assets or projected({into: MAX_EXTRA_PENCE}) < amount:
        return dict(result, required_extra_monthly_pence=MAX_EXTRA_PENCE, reachable=False)
    short, enough = 0, MAX_EXTRA_PENCE
    while enough - short > 1:  # bisection: about 27 rounds
        middle = (short + enough) // 2
        if projected({into: middle}) >= amount:
            enough = middle
        else:
            short = middle
    return dict(result, required_extra_monthly_pence=enough)


def milestones(conn, today: str, inflation: float = 0.0) -> "list[dict]":
    current = net_worth(conn)["net_pence"]
    series = project_portfolio(conn, MAX_YEARS, inflation,
                               stop_contributions_after_years=retirement.paying_years(conn, today))["months"]
    reached = [amount for amount in MILESTONES if amount <= current][-1:]
    ahead = [amount for amount in MILESTONES if amount > current][:3]
    result = [{"amount_pence": amount, "reached": True, "months_to_reach": 0} for amount in reached]
    for amount in ahead:
        first = next((p["month"] for p in series if p["net_pence"] >= amount), None)
        result.append({"amount_pence": amount, "reached": False, "months_to_reach": first})
    return result
