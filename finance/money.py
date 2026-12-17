"""Money is integer pence everywhere."""
import re

_AMOUNT = re.compile(r"(-?)([0-9]{1,12})(?:\.([0-9]{0,2}))?")
_ERROR = "Enter an amount like 1234.50"


def parse_pence(text: str) -> int:
    if not isinstance(text, str):
        raise ValueError(_ERROR)
    match = _AMOUNT.fullmatch(re.sub(r"[£,\s]", "", text))
    if not match:
        raise ValueError(_ERROR)
    sign, pounds, pennies = match.groups()
    pence = int(pounds) * 100 + int((pennies or "").ljust(2, "0"))
    return -pence if sign else pence


def format_gbp(pence: int) -> str:
    pounds, pennies = divmod(abs(pence), 100)
    return "%s£%s.%02d" % ("-" if pence < 0 else "", format(pounds, ","), pennies)
