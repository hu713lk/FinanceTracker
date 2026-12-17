"""What a debt costs: its saved terms and, for cards, how much of the limit is used."""
from .validate import require

LIABILITY_TYPES = {"credit_card", "loan", "mortgage"}
_FIELDS = ("apr", "monthly_payment_pence", "credit_limit_pence", "term_months")


def get_terms(conn, account_id: int):
    require(conn, "accounts", account_id)
    row = conn.execute("SELECT %s FROM debt_terms WHERE account_id = ?" % ", ".join(_FIELDS),
                       (account_id,)).fetchone()
    return dict(row) if row else None


def set_terms(conn, account_id: int, apr: float, monthly_payment_pence: int,
              credit_limit_pence: int = None, term_months: int = None) -> None:
    if require(conn, "accounts", account_id)["type"] not in LIABILITY_TYPES:
        raise ValueError("Only debts have payment terms")
    if not 0 <= apr <= 1:  # also False for NaN
        raise ValueError("APR must be between 0% and 100%")
    if monthly_payment_pence < 0:
        raise ValueError("Monthly payment cannot be negative")
    if credit_limit_pence is not None and credit_limit_pence <= 0:
        raise ValueError("Enter a credit limit above zero, or leave it empty")
    if term_months is not None and not 1 <= term_months <= 1200:
        raise ValueError("Enter a term between 1 and 1200 months, or leave it empty")
    with conn:
        conn.execute("INSERT OR REPLACE INTO debt_terms VALUES (?, ?, ?, ?, ?)",
                     (account_id, apr, monthly_payment_pence, credit_limit_pence, term_months))


def utilisation(conn, account_id: int):
    """Balance over limit, or None when there is no limit."""
    terms = get_terms(conn, account_id)
    if not terms or not terms["credit_limit_pence"]:
        return None
    last = conn.execute("SELECT pence FROM snapshots WHERE account_id = ? ORDER BY date DESC LIMIT 1",
                        (account_id,)).fetchone()
    return (last["pence"] if last else 0) / terms["credit_limit_pence"]
