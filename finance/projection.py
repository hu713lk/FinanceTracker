"""Compound growth with monthly contributions. Assumptions, not forecasts."""

MIN_RATE = -0.99
MAX_RATE = 1.0
MAX_INFLATION = 0.5
MAX_YEARS = 60


def project(balance_pence: int, annual_rate: float, monthly_contribution_pence,
            years: int, inflation: float = 0.0,
            stop_contributions_after_month: int = None) -> list:
    """The monthly contribution is one figure, or a list with one for each year."""
    # Chained comparisons are False for NaN, so it is rejected too.
    if not MIN_RATE <= annual_rate <= MAX_RATE:
        raise ValueError("Growth rate must be between -99% and 100%")
    if not -MAX_INFLATION <= inflation <= MAX_INFLATION:
        raise ValueError("Inflation must be between -50% and 50%")
    months = max(0, min(years, MAX_YEARS)) * 12
    by_year = monthly_contribution_pence
    if not isinstance(by_year, list):
        by_year = [by_year]
    balance = float(balance_pence)
    points = []
    for month in range(months + 1):
        if month:
            paying = stop_contributions_after_month is None or month <= stop_contributions_after_month
            balance = balance * (1 + annual_rate / 12) + (
                by_year[min((month - 1) // 12, len(by_year) - 1)] if paying else 0)
        value = balance / (1 + inflation) ** (month / 12) if inflation > 0 else balance
        points.append({"month": month, "balance_pence": round(value)})
    return points


def scenarios(balance_pence: int, annual_rate: float, monthly_contribution_pence: int,
              years: int, inflation: float = 0.0, spread: float = 0.02) -> dict:
    def run(rate):
        return project(balance_pence, rate, monthly_contribution_pence, years, inflation)

    base = run(annual_rate)
    return {"low": run(max(MIN_RATE, annual_rate - spread)), "base": base,
            "high": run(min(MAX_RATE, annual_rate + spread))}
