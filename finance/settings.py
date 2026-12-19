"""Preferences, stored by the server so the desktop app remembers them."""
from .money import parse_pence

DEFAULTS = {"theme": "dark", "inflation": 2.5, "real_terms": False,
            "pension_annual_allowance_pence": 6_000_000, "sample_mode": False}


def _check(key: str, value):
    if key == "theme" and value in ("dark", "light"):
        return value
    # bool is a kind of int, so rule it out before the number check.
    if key == "inflation" and type(value) in (int, float) and 0 <= value <= 20:
        return float(value)
    if key == "real_terms" and type(value) is bool:
        return value
    if key == "pension_annual_allowance":
        pence = parse_pence(value)
        if pence < 0:
            raise ValueError("The allowance cannot be negative")
        return pence
    messages = {"theme": "Choose the dark or light theme",
                "inflation": "Inflation must be between 0% and 20%",
                "real_terms": "Choose whether to show today's money"}
    raise ValueError(messages.get(key, "Unknown setting"))


def get(conn) -> dict:
    result = dict(DEFAULTS)
    for row in conn.execute("SELECT key, value FROM settings"):
        key, text = row["key"], row["value"]
        if key == "theme":
            result[key] = text
        elif key == "inflation":
            result[key] = float(text)
        elif key == "real_terms":
            result[key] = text == "1"
        elif key == "sample_mode":  # set by loading or leaving sample data only
            result[key] = text == "1"
        elif key == "pension_annual_allowance_pence":
            result[key] = int(text)
    return result


def update(conn, changes: dict) -> None:
    """Checks every value before saving any."""
    if not changes:
        raise ValueError("Nothing to change")
    checked = {key: _check(key, value) for key, value in changes.items()}
    with conn:
        for key, value in checked.items():
            text = ("1" if value else "0") if key == "real_terms" else str(value)
            if key == "pension_annual_allowance":   # typed in pounds, kept in pence
                key = "pension_annual_allowance_pence"
            conn.execute("INSERT INTO settings (key, value) VALUES (?, ?) "
                         "ON CONFLICT (key) DO UPDATE SET value = excluded.value", (key, text))
