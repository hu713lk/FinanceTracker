"""Employer contributions and the annual allowance. Not tax advice."""
from . import isa, settings
from .validate import require

SOURCES = ("employee", "employer")


def _check_pension(conn, account_id: int) -> None:
    if require(conn, "accounts", account_id)["type"] != "pension":
        raise ValueError("That is not a pension account")


def set_employer_contribution(conn, account_id: int, monthly_pence: int) -> None:
    _check_pension(conn, account_id)
    if monthly_pence < 0:
        raise ValueError("The employer contribution cannot be negative")
    with conn:
        conn.execute("INSERT OR REPLACE INTO pension_terms VALUES (?, ?)", (account_id, monthly_pence))


def get_employer_contribution(conn, account_id: int) -> int:
    require(conn, "accounts", account_id)
    row = conn.execute("SELECT employer_monthly_pence FROM pension_terms WHERE account_id = ?",
                       (account_id,)).fetchone()
    return row[0] if row else 0


def check_source(source: str) -> str:
    if source not in SOURCES:
        raise ValueError("Choose whether you or your employer paid")
    return source


def add_contribution(conn, account_id: int, date: str, pence: int, source: str = "employee") -> None:
    _check_pension(conn, account_id)
    if pence == 0:
        raise ValueError("Enter an amount other than zero")
    with conn:
        isa.insert_contribution(conn, account_id, date, pence, check_source(source))


def allowance_summary(conn, tax_year: str) -> dict:
    paid = dict.fromkeys(SOURCES, 0)
    for row in conn.execute("""
            SELECT c.source, SUM(c.pence) FROM contributions c JOIN accounts a ON a.id = c.account_id
            WHERE a.type = 'pension' AND a.deleted_at IS NULL AND c.date BETWEEN ? AND ?
            GROUP BY c.source""", isa.year_range(tax_year)):
        paid[row[0]] = row[1]
    allowance = settings.get(conn)["pension_annual_allowance_pence"]
    used = paid["employee"] + paid["employer"]
    return {"tax_year": tax_year, "allowance_pence": allowance, "used_pence": used,
            "remaining_pence": max(0, allowance - used), "over_allowance": used > allowance,
            "employee_pence": paid["employee"], "employer_pence": paid["employer"]}
