"""Living off savings after retiring: what is spent, from where, and the tax on it. Not advice.

Checked on 26 December 2026 against:
  https://www.gov.uk/tax-on-pension/tax-free
  https://www.gov.uk/government/publications/increasing-normal-minimum-pension-age
  https://www.gov.uk/lifetime-isa/withdrawing-money-from-your-lifetime-isa
"""
from functools import lru_cache

from . import tax

LIQUID_TYPES = {"current_savings", "cash_isa", "stocks_isa", "lifetime_isa", "pension", "stock_plan",
                "other_holding"}
TAX_FREE_SHARE = 0.25             # of each pension withdrawal...
TAX_FREE_LIMIT_PENCE = 26_827_500  # ...until this much has been taken tax-free
LIFETIME_ISA_AGE = 60
_NOTHING = 0.5  # less than a penny


def pension_age(date_of_birth: str, retires: str) -> int:
    """55, or 57 from 6 April 2028. Being 55 before then only helps if you have also retired by then."""
    return 55 if date_of_birth < "1973-04-06" and retires < "2028-04-06" else 57


@lru_cache(maxsize=20_000)  # goals run the same years many times over
def _yearly(spending: float, state: float, region: str, scale: float, free: float) -> tuple:
    """(needed from savings, needed from a pension before tax, tax on the state pension), pounds a year.

    Either source alone covers the spending and the tax due, on top of the state pension.
    """
    state_tax = tax.income_tax(state, region, scale)
    from_savings = max(0.0, spending + state_tax - state)
    gross = from_savings
    for _ in range(100):  # each pass shrinks the error, because no band takes it all
        better = max(0.0, spending - state + tax.income_tax(state + gross * (1 - free), region, scale))
        done = abs(better - gross) < 0.001
        gross = better
        if done:
            break
    return from_savings, gross, state_tax


def apply_changes(balance: float, due: list, short: dict) -> float:
    """The balance after these changes. What it cannot cover is added to `short`, by name."""
    for name, pence in due:
        floor = min(balance, 0.0)
        balance += pence
        if pence < 0 and balance < floor:
            short[name] = short.get(name, 0) + floor - balance
            balance = floor
    return balance


def _take(balances: list, indexes: list, wanted: float) -> float:
    """Takes from these pots in proportion to their size. Returns what could be had."""
    available = sum(max(0.0, balances[i]) for i in indexes)
    taken = min(wanted, available)
    if taken > 0:
        for i in indexes:
            balances[i] -= taken * max(0.0, balances[i]) / available
    return taken


def simulate(pots: list, months: int, spending_pence: int, state_pension_pence: int = 0,
             state_pension_month: int = 0, inflation: float = 0.0, start_month: int = 0,
             region: str = "england", tax_year: int = tax.BASE_YEAR, other_pension_pence: int = 0,
             other_pension_month: int = 0, changes: list = None) -> dict:
    """Month by month from retiring. Yearly amounts are in today's money.

    Each pot is {"balance_pence", "rate", "pension", "open_month"}; money in it cannot be used before
    that month. Other savings are spent first, then pensions. `start_month` is how far off retiring
    is, for prices, and `tax_year` is the one today. The other pension pays an income for life.
    `changes` has {month: [(name, pence)]} for each pot.
    """
    short = {}
    balances = [float(pot["balance_pence"]) for pot in pots]
    values = [[round(balance)] for balance in balances]
    free, tax_free = TAX_FREE_SHARE, 0.0
    depleted = gap_from = gap_to = None
    tax_today = 0.0
    year = None
    for month in range(1, months + 1):
        balances = [b * (1 + pot["rate"] / 12) for b, pot in zip(balances, pots)]
        if changes:
            balances = [apply_changes(b, due[month], short) if month in due else b
                        for b, due in zip(balances, changes)]
        prices = (1 + inflation) ** ((start_month + month) / 12)
        if (month - 1) % 12 == 0 or month in (state_pension_month, other_pension_month) or year is None:
            state = ((state_pension_pence if month >= state_pension_month else 0)
                     + (other_pension_pence if month >= other_pension_month else 0)) * prices / 100
            scale = tax.band_scale(tax_year + (start_month + month - 1) // 12, inflation)
            year = _yearly(spending_pence * prices / 100, state, region, scale, free)
            year_prices = prices
        savings_need, pension_need, state_tax = (pounds * 100 / 12 * prices / year_prices for pounds in year)

        usable = [i for i, pot in enumerate(pots) if month >= pot["open_month"]]
        left = savings_need - _take(balances, [i for i in usable if not pots[i]["pension"]], savings_need)
        if savings_need > 0:
            tax_today += state_tax / prices
        if left > _NOTHING:
            before_tax = pension_need / savings_need  # pension pounds for each pound spent
            taken = _take(balances, [i for i in usable if pots[i]["pension"]], left * before_tax)
            left -= taken / before_tax
            tax_today += (taken - taken / before_tax) / prices
            tax_free += taken * free
            if free and tax_free >= TAX_FREE_LIMIT_PENCE:
                free, year = 0.0, None
        if savings_need > 0:
            if sum(max(0.0, b) for b in balances) < _NOTHING:
                depleted = month if depleted is None else depleted
            elif depleted is not None:  # money has arrived since, so that was a gap and not the end
                gap_from = depleted if gap_from is None else gap_from
                gap_to, depleted = month - 1, None
            elif left > _NOTHING:  # there is money, but it cannot be touched yet
                gap_from = month if gap_from is None else gap_from
                gap_to = month
        for value, balance in zip(values, balances):
            value.append(round(balance))
    return {"values": values, "depleted_month": depleted, "gap_from_month": gap_from, "gap_to_month": gap_to,
            "tax_today_pence": round(tax_today), "short": short}
