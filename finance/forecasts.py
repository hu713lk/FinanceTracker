"""What the app projected at past check-ins, against what happened."""
import datetime

from . import retirement, saved
from .accounts import net_worth
from .portfolio import project_portfolio

KEY = "forecasts"
_YEARS = 5   # how far each one is kept
_MOST = 36   # one a month
_SOONEST_DAYS = 28
_MONTH_DAYS = 365.25 / 12


def record(conn, today: str) -> None:
    """Keeps today's projection, replacing any from earlier this month."""
    months = project_portfolio(conn, _YEARS, drawing=retirement.drawing(conn, today))["months"]
    kept = [f for f in saved.read(conn, KEY, []) if f["date"][:7] != today[:7]]
    kept.append({"date": today, "net_pence": [point["net_pence"] for point in months]})
    saved.write(conn, KEY, sorted(kept, key=lambda f: f["date"])[-_MOST:])


def _expected(forecast: dict, days: int):
    """Between the two nearest months, or None past the end."""
    values = forecast["net_pence"]
    month, part = divmod(days / _MONTH_DAYS, 1)
    month = int(month)
    if month + 1 >= len(values):
        return None
    return round(values[month] + (values[month + 1] - values[month]) * part)


def compare(conn, today: str) -> dict:
    """Judged on the day of your newest balance, not today, so an old balance is not held against you."""
    forecasts = saved.read(conn, KEY, [])
    newest = conn.execute("SELECT MAX(s.date) FROM snapshots s JOIN accounts a ON a.id = s.account_id "
                          "WHERE a.deleted_at IS NULL AND s.date <= ?", (today,)).fetchone()[0]
    actual = net_worth(conn)["net_pence"]
    found = []
    for forecast in forecasts if newest else []:
        days = (datetime.date.fromisoformat(newest) - datetime.date.fromisoformat(forecast["date"])).days
        expected = _expected(forecast, days) if days >= _SOONEST_DAYS else None
        if expected is not None:
            found.append({"date": forecast["date"], "days": days, "start_pence": forecast["net_pence"][0],
                          "expected_pence": expected, "difference_pence": actual - expected})
    # About a year back says the most: long enough to matter, recent enough to act on.
    main = min(found, key=lambda f: abs(f["days"] - 365)) if found else None
    return {"started": forecasts[0]["date"] if forecasts else None, "as_of": newest, "actual_pence": actual,
            "main": main, "all": found[::-1]}
