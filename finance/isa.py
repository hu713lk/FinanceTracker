"""ISA allowance use per UK tax year (6 April to 5 April)."""
import re

from .validate import check_date, require

ISA_TYPES = ("cash_isa", "stocks_isa", "lifetime_isa")
ALLOWANCE_PENCE = 2_000_000
# https://www.gov.uk/lifetime-isa, checked on 26 December 2026. The limit is part of the ISA allowance.
LIFETIME_ALLOWANCE_PENCE = 400_000
LIFETIME_BONUS = 0.25
LIFETIME_BONUS_UNTIL_AGE = 50


def _label(start_year: int) -> str:
    return "%d/%02d" % (start_year, (start_year + 1) % 100)


def tax_year_label(date: str) -> str:
    check_date(date)
    year = int(date[:4])
    return _label(year if date[5:] >= "04-06" else year - 1)


def add_contribution(conn, account_id: int, date: str, pence: int) -> None:
    if require(conn, "accounts", account_id)["type"] not in ISA_TYPES:
        raise ValueError("Contributions can only be added to an ISA")
    if pence == 0:
        raise ValueError("Enter an amount other than zero")
    with conn:
        insert_contribution(conn, account_id, date, pence)


def insert_contribution(conn, account_id: int, date: str, pence: int, source: str = "employee") -> None:
    """Does not commit."""
    conn.execute("INSERT INTO contributions (account_id, date, pence, source) VALUES (?, ?, ?, ?)",
                 (account_id, check_date(date), pence, source))


def year_range(tax_year: str):
    """The first and last day of a tax year written like 2026/27."""
    match = re.fullmatch(r"([0-9]{4})/[0-9]{2}", tax_year or "")
    if not match or _label(int(match.group(1))) != tax_year:
        raise ValueError("Enter a tax year like 2026/27")
    start = int(match.group(1))
    return "%d-04-06" % start, "%d-04-05" % (start + 1)


def isa_summary(conn, tax_year: str) -> dict:
    first, last = year_range(tax_year)
    marks = ",".join("?" * len(ISA_TYPES))
    rows = conn.execute("""
        SELECT a.id AS account_id, a.name, a.type, COALESCE(SUM(c.pence), 0) AS used_pence
        FROM accounts a
        LEFT JOIN contributions c ON c.account_id = a.id AND c.date BETWEEN ? AND ?
        WHERE a.type IN (%s) AND a.deleted_at IS NULL
        GROUP BY a.id ORDER BY a.name COLLATE NOCASE, a.id""" % marks,
                        (first, last) + ISA_TYPES)
    by_account = [dict(row) for row in rows]
    lifetime = [row["used_pence"] for row in by_account if row["type"] == "lifetime_isa"]
    used = sum(row["used_pence"] for row in by_account)
    return {"tax_year": tax_year, "allowance_pence": ALLOWANCE_PENCE, "used_pence": used,
            "remaining_pence": max(0, ALLOWANCE_PENCE - used),
            "over_allowance": used > ALLOWANCE_PENCE, "by_account": by_account,
            "lifetime": {"used_pence": sum(lifetime), "allowance_pence": LIFETIME_ALLOWANCE_PENCE,
                         "bonus_pence": round(max(0, min(sum(lifetime), LIFETIME_ALLOWANCE_PENCE)) * LIFETIME_BONUS),
                         "over_allowance": sum(lifetime) > LIFETIME_ALLOWANCE_PENCE} if lifetime else None}
