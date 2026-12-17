"""Money is integer pence everywhere."""
import re
from decimal import Decimal

_AMOUNT = re.compile(r"(-?)([0-9]{1,12})(?:\.([0-9]*))?([km]?)", re.IGNORECASE)
_ERROR = "Enter an amount like 1234.50"
# How many decimal places one unit of each suffix can hold without splitting a penny.
_PLACES = {"": 2, "k": 5, "m": 8}
_MAX_PENCE = 10 ** 14


def parse_pence(text: str) -> int:
    if not isinstance(text, str):
        raise ValueError(_ERROR)
    match = _AMOUNT.fullmatch(re.sub(r"[£,\s]", "", text))
    if not match:
        raise ValueError(_ERROR)
    sign, pounds, decimals, suffix = match.groups()
    decimals = decimals or ""
    places = _PLACES[suffix.lower()]
    if len(decimals) > places:
        raise ValueError(_ERROR)
    pence = int(pounds + decimals.ljust(places, "0"))
    if pence >= _MAX_PENCE:
        raise ValueError(_ERROR)
    return -pence if sign else pence


def format_gbp(pence: int) -> str:
    pounds, pennies = divmod(abs(pence), 100)
    return "%s£%s.%02d" % ("-" if pence < 0 else "", format(pounds, ","), pennies)


def parse_unit_price(text: str) -> float:
    """Pounds per unit, with as many decimals as a fund quotes, to pence per unit."""
    match = isinstance(text, str) and re.fullmatch(
        r"([0-9]{1,12}(?:\.[0-9]{0,8})?)([km]?)", re.sub(r"[£,\s]", "", text), re.IGNORECASE)
    if match:
        scale = {"": 100, "k": 100_000, "m": 100_000_000}[match.group(2).lower()]
        pence = Decimal(match.group(1)) * scale
        if pence < _MAX_PENCE:
            return float(pence)
    raise ValueError("Enter a price like 65.43")
