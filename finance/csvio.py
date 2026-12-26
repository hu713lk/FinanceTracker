"""CSV import and export, database backup and reset."""
import csv
import datetime
import io
import os
import re
import sqlite3
import tempfile
from contextlib import closing

from .accounts import set_balance
from .money import parse_pence
from .validate import require

EXPORT_HEADER = ["account", "type", "date", "balance"]


def _parse_date(text: str) -> str:
    text = text.strip()
    pattern = "%d/%m/%Y" if re.fullmatch(r"[0-9]{1,2}/[0-9]{1,2}/[0-9]{4}", text) else "%Y-%m-%d"
    try:
        return datetime.datetime.strptime(text, pattern).date().isoformat()
    except ValueError:
        raise ValueError("Enter a date as DD/MM/YYYY") from None


def import_balances(conn, account_id: int, csv_text: str) -> dict:
    account = require(conn, "accounts", account_id)
    if not isinstance(csv_text, str):
        raise ValueError("Choose a CSV file")
    imported = 0
    errors = []
    good = []
    reader = csv.reader(io.StringIO(csv_text.lstrip("\ufeff"), newline=""))
    try:
        header = [cell.strip().lower() for cell in next(reader, [])]
        value_name = "balance" if "balance" in header else "amount"
        if "date" not in header or value_name not in header:
            return {"imported": 0, "errors": [
                {"line": 1, "message": "The file needs a date column and a balance column"}]}
        date_at, value_at = header.index("date"), header.index(value_name)
        for row in reader:
            if not any(cell.strip() for cell in row):
                continue
            try:
                # Our own export holds every account, so keep only the chosen one.
                if header == EXPORT_HEADER and row[:2] != [account["name"], account["type"]]:
                    raise ValueError("Row belongs to a different account")
                if len(row) <= max(date_at, value_at):
                    raise ValueError("Row is missing columns")
                good.append((reader.line_num, _parse_date(row[date_at]), parse_pence(row[value_at])))
            except ValueError as err:
                errors.append({"line": reader.line_num, "message": str(err)})
    except csv.Error:
        errors.append({"line": reader.line_num, "message": "Could not read the file from this line"})
    # The last row for a date wins. Many banks list newest first, so turn those around.
    if good and good[0][1] > good[-1][1]:
        good.reverse()
    for line, date, pence in good:
        try:
            set_balance(conn, account_id, date, pence)
            imported += 1
        except ValueError as err:
            errors.append({"line": line, "message": str(err)})
    errors.sort(key=lambda error: error["line"])
    return {"imported": imported, "errors": errors}


def export_csv(conn) -> str:
    out = io.StringIO(newline="")
    writer = csv.writer(out)
    writer.writerow(EXPORT_HEADER)
    rows = conn.execute("""
        SELECT a.name, a.type, s.date, s.pence FROM snapshots s
        JOIN accounts a ON a.id = s.account_id
        WHERE a.deleted_at IS NULL ORDER BY a.name, a.id, s.date""")
    for row in rows:
        pounds, pennies = divmod(abs(row["pence"]), 100)
        sign = "-" if row["pence"] < 0 else ""
        writer.writerow([row["name"], row["type"], row["date"], "%s%d.%02d" % (sign, pounds, pennies)])
    return out.getvalue()


def backup_bytes(db_path: str) -> bytes:
    with tempfile.TemporaryDirectory() as tmp:
        copy_path = os.path.join(tmp, "backup.db")
        with closing(sqlite3.connect(db_path)) as source, closing(sqlite3.connect(copy_path)) as target:
            source.backup(target)
        with open(copy_path, "rb") as handle:
            return handle.read()


def reset(conn) -> None:
    with conn:
        for table in ("notes", "targets", "pots", "contributions", "snapshots", "accounts"):
            conn.execute("DELETE FROM %s" % table)
        # Personal plans are data, unlike the theme.
        conn.execute("DELETE FROM settings WHERE key IN ('retirement_plan', 'allocation_target', "
                     "'income_plan', 'scenarios', 'events', 'forecasts', 'spending_rules', 'sample_mode')")
