"""Saved growth rate and monthly contribution for each account."""
import datetime

from . import pension, recurring
from .defaults import DEFAULT_RATES
from .projection import MAX_RATE, MIN_RATE
from .validate import require


def get(conn, account_id: int) -> dict:
    account = require(conn, "accounts", account_id)
    row = conn.execute(
        "SELECT annual_rate, monthly_contribution_pence FROM account_assumptions WHERE account_id = ?",
        (account_id,)).fetchone()
    if row:
        return dict(row)
    return {"annual_rate": DEFAULT_RATES[account["type"]], "monthly_contribution_pence": 0}


def _rules(conn, account_id: int) -> dict:
    return recurring.active_monthly(conn, account_id, datetime.date.today().isoformat())


def own_monthly_pence(conn, account_id: int) -> int:
    """What you pay in yourself. Regular payments, where there are any, stand in for the typed figure."""
    saved = get(conn, account_id)["monthly_contribution_pence"]
    return _rules(conn, account_id).get("employee", saved)


def total_monthly_pence(conn, account_id: int) -> int:
    """Everything paid in each month: your own saving and an employer's."""
    employer = _rules(conn, account_id).get("employer")
    if employer is None:
        employer = pension.get_employer_contribution(conn, account_id)
    return own_monthly_pence(conn, account_id) + employer


def set(conn, account_id: int, annual_rate: float, monthly_contribution_pence: int) -> None:
    require(conn, "accounts", account_id)
    if not MIN_RATE <= annual_rate <= MAX_RATE:  # also False for NaN
        raise ValueError("Growth rate must be between -99% and 100%")
    if monthly_contribution_pence < 0:
        raise ValueError("Monthly contribution cannot be negative")
    with conn:
        conn.execute(
            "INSERT INTO account_assumptions VALUES (?, ?, ?) ON CONFLICT (account_id) DO UPDATE SET "
            "annual_rate = excluded.annual_rate, "
            "monthly_contribution_pence = excluded.monthly_contribution_pence",
            (account_id, annual_rate, monthly_contribution_pence))
