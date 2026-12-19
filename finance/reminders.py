"""What is coming up: dated notes, the end of the ISA year and an overdue check-in."""
import datetime

from . import checkin, isa, notes
from .money import format_gbp


def upcoming(conn, today: str, within_days: int = 30) -> list:
    now = datetime.date.fromisoformat(today)
    found = []

    def add(kind, text, date, account_id=None, note_id=None):
        found.append({"kind": kind, "text": text, "date": date.isoformat(), "account_id": account_id,
                      "note_id": note_id, "days_until": (date - now).days})

    for note in notes.list(conn):
        if note["done"] or not note["remind_on"]:
            continue
        date = datetime.date.fromisoformat(note["remind_on"])
        if (date - now).days <= within_days:
            add("note", note["text"], date, note["account_id"], note["id"])

    year_end = datetime.date(now.year, 4, 5)
    if year_end < now:
        year_end = year_end.replace(year=now.year + 1)
    if now >= year_end.replace(month=2, day=1):  # about the last two months of the tax year
        summary = isa.isa_summary(conn, isa.tax_year_label(today))
        if summary["by_account"] and summary["remaining_pence"]:
            add("isa_year_end", "%s of your ISA allowance is unused. The tax year ends on 5 April."
                % format_gbp(summary["remaining_pence"]), year_end)

    days = checkin.days_since_update(conn, today)
    if days is not None and days > 28:
        add("checkin_due", "Your monthly check-in is due.", now - datetime.timedelta(days=days - 28))

    return sorted(found, key=lambda r: r["date"])
