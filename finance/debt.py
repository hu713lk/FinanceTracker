"""What a debt costs: its saved terms and, for cards, how much of the limit is used."""
import datetime

from .validate import require

LIABILITY_TYPES = {"credit_card", "loan", "mortgage"}
_FIELDS = ("apr", "monthly_payment_pence", "credit_limit_pence", "term_months", "due_day")
KEEP = object()  # leaves the saved due day as it is


def get_terms(conn, account_id: int):
    require(conn, "accounts", account_id)
    row = conn.execute("SELECT %s FROM debt_terms WHERE account_id = ?" % ", ".join(_FIELDS),
                       (account_id,)).fetchone()
    return dict(row) if row else None


def set_terms(conn, account_id: int, apr: float, monthly_payment_pence: int,
              credit_limit_pence: int = None, term_months: int = None,
              due_day: int = KEEP, today: str = None) -> None:
    """Saves the terms. Card payments are tracked from the day a due day is first saved."""
    kind = require(conn, "accounts", account_id)["type"]
    if kind not in LIABILITY_TYPES:
        raise ValueError("Only debts have payment terms")
    if not 0 <= apr <= 1:  # also False for NaN
        raise ValueError("APR must be between 0% and 100%")
    if monthly_payment_pence < 0:
        raise ValueError("Monthly payment cannot be negative")
    if credit_limit_pence is not None and credit_limit_pence <= 0:
        raise ValueError("Enter a credit limit above zero, or leave it empty")
    if term_months is not None and not 1 <= term_months <= 1200:
        raise ValueError("Enter a term between 1 and 1200 months, or leave it empty")
    if due_day is not None and due_day is not KEEP:
        if kind != "credit_card":
            raise ValueError("Only credit cards have a payment due day")
        if type(due_day) is not int or not 1 <= due_day <= 31:
            raise ValueError("Enter a payment due day from 1 to 31, or leave it empty")
    with conn:
        # Lock before reading, so a payment marked at the same moment is not overwritten.
        conn.execute("BEGIN IMMEDIATE")
        old = conn.execute("SELECT due_day, due_from, paid_month FROM debt_terms WHERE account_id = ? "
                           "AND due_day IS NOT NULL", (account_id,)).fetchone()
        if due_day is KEEP:
            due_day = old["due_day"] if old else None
        due_from = paid_month = None
        if due_day is not None:
            due_from = today or datetime.date.today().isoformat()
            if old:  # a changed day must not bring back a month already paid
                due_from, paid_month = old["due_from"], old["paid_month"]
        conn.execute("INSERT OR REPLACE INTO debt_terms (account_id, apr, monthly_payment_pence, "
                     "credit_limit_pence, term_months, due_day, due_from, paid_month) "
                     "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                     (account_id, apr, monthly_payment_pence, credit_limit_pence, term_months,
                      due_day, due_from, paid_month))


def utilisation(conn, account_id: int):
    """Balance over limit, or None when there is no limit."""
    terms = get_terms(conn, account_id)
    if not terms or not terms["credit_limit_pence"]:
        return None
    last = conn.execute("SELECT pence FROM snapshots WHERE account_id = ? ORDER BY date DESC LIMIT 1",
                        (account_id,)).fetchone()
    return (last["pence"] if last else 0) / terms["credit_limit_pence"]


MAX_MONTHS = 600


def payoff(balance_pence: int, apr: float, monthly_payment_pence: int,
           extra_monthly_pence: int = 0) -> dict:
    """Month by month with interest at apr / 12, an estimate of how a UK APR behaves."""
    if not 0 <= apr <= 1 or monthly_payment_pence < 0 or extra_monthly_pence < 0:
        raise ValueError("APR must be 0% to 100% and payments cannot be negative")
    balance = max(0, balance_pence)
    payment = monthly_payment_pence + extra_monthly_pence
    clears = payment > round(balance * apr / 12)
    interest_total = month = 0
    series = [{"month": 0, "balance_pence": balance}]
    while balance and month < MAX_MONTHS:
        month += 1
        interest = round(balance * apr / 12)
        interest_total += interest
        balance = max(0, balance + interest - payment)
        series.append({"month": month, "balance_pence": balance})
    return {"months": month if clears and not balance else (0 if balance_pence <= 0 else None),
            "total_interest_pence": interest_total, "series": series}
