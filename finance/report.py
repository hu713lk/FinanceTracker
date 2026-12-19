"""A summary of one period, as figures and as a page to print. No forecasts, no advice."""
import datetime
import html

from . import accounts, isa, reminders, settings, targets
from .debt import LIABILITY_TYPES
from .money import format_gbp
from .validate import check_date

TYPE_NAMES = {
    "current_savings": "Current and savings", "cash_isa": "Cash ISA", "stocks_isa": "Stocks and shares ISA",
    "lifetime_isa": "Lifetime ISA", "pension": "Pension", "stock_plan": "Stock plan",
    "other_holding": "Other holding", "credit_card": "Credit card", "loan": "Loan",
    "mortgage": "Mortgage", "property": "Property",
}


def preset(conn, name: str, today: str) -> "tuple[str, str]":
    day = datetime.date.fromisoformat(today)
    if name == "last_month":  # the previous calendar month
        end = day.replace(day=1) - datetime.timedelta(days=1)
        return end.replace(day=1).isoformat(), end.isoformat()
    if name == "last_12_months":
        return accounts.period_start("1y", today), today
    if name == "tax_year":
        return isa.year_range(isa.tax_year_label(today))[0], today
    if name == "all_time":
        history = accounts.net_worth_history(conn)
        return (min(history[0]["date"], today) if history else today), today
    raise ValueError("Choose a period")


def _price_change(conn, start: str, end: str) -> int:
    """What price moves did to the units held now. Purchases are not counted as gains."""
    total = 0
    holdings = conn.execute("""
        SELECT h.id, h.units FROM holdings h JOIN accounts a ON a.id = h.account_id
        WHERE h.deleted_at IS NULL AND a.deleted_at IS NULL""").fetchall()
    for holding in holdings:
        last = conn.execute("SELECT price_pence FROM holding_prices WHERE holding_id = ? AND date <= ? "
                            "ORDER BY date DESC LIMIT 1", (holding["id"], end)).fetchone()
        first = conn.execute("SELECT price_pence FROM holding_prices WHERE holding_id = ? AND date <= ? "
                             "ORDER BY date DESC LIMIT 1", (holding["id"], start)).fetchone()
        first = first or conn.execute(
            "SELECT price_pence FROM holding_prices WHERE holding_id = ? AND date BETWEEN ? AND ? "
            "ORDER BY date LIMIT 1", (holding["id"], start, end)).fetchone()
        if first and last:
            total += round(holding["units"] * (last[0] - first[0]))
    return total


def build(conn, start: str, end: str, today: str) -> dict:
    if check_date(start) > check_date(end):
        raise ValueError("The start date is after the end date")
    before, after = accounts.net_worth_at(conn, start), accounts.net_worth_at(conn, end)
    change = after["net_pence"] - before["net_pence"]

    by_type = []
    for kind in accounts.TYPES:
        if kind in before["by_type"] or kind in after["by_type"]:
            first, last = before["by_type"].get(kind, 0), after["by_type"].get(kind, 0)
            by_type.append({"type": kind, "start_pence": first, "end_pence": last,
                            "change_pence": last - first})

    old, new = accounts.balances_at(conn, start), accounts.balances_at(conn, end)
    movers, repaid = [], 0
    for account_id, (name, kind, pence) in new.items():
        first = old[account_id][2] if account_id in old else 0
        owed = kind in LIABILITY_TYPES
        effect = (first - pence) if owed else (pence - first)  # on net worth
        if effect:
            movers.append({"account_id": account_id, "name": name, "change_pence": effect})
        # A debt first recorded during the period has not been "added to".
        if owed and account_id in old:
            repaid += first - pence
    movers.sort(key=lambda m: -abs(m["change_pence"]))

    chosen = settings.get(conn)
    inflation = chosen["inflation"] / 100 if chosen["real_terms"] else 0.0
    goals = [dict(goal, **targets.status(conn, goal["id"], today, inflation)) for goal in targets.list(conn)]

    return {
        "start": start, "end": end,
        "starts_empty": not before["by_type"] and bool(after["by_type"]),
        "net_start_pence": before["net_pence"], "net_end_pence": after["net_pence"], "change_pence": change,
        "change_percent": round(change * 100 / before["net_pence"], 1) if before["net_pence"] > 0 else None,
        "by_type": by_type, "biggest_movers": movers[:3],
        "isa": isa.isa_summary(conn, isa.tax_year_label(end)),
        "goals": goals, "debt_reduced_pence": repaid,
        "investment_gain_pence": _price_change(conn, start, end),
        "reminders": reminders.upcoming(conn, today),
    }


_STYLE = """
body { font: 14px/1.5 system-ui, "Segoe UI", sans-serif; color: #14181d; background: #fff;
       max-width: 760px; margin: 32px auto; padding: 0 16px; }
h1 { font-size: 24px; margin: 0; } h2 { font-size: 16px; margin: 24px 0 8px; }
.muted { color: #555e6b; } .figure { font-size: 28px; font-weight: 700; margin: 4px 0; }
table { width: 100%; border-collapse: collapse; }
th, td { text-align: left; padding: 5px 8px; border-bottom: 1px solid #d5d9e0; }
.n { text-align: right; white-space: nowrap; }
@media print { body { margin: 0; max-width: none; } .hint { display: none; }
  h2 { break-after: avoid; } tr { break-inside: avoid; } @page { margin: 15mm; } }
"""


def _day(iso: str) -> str:
    return "/".join(reversed(iso.split("-")))


def _signed(pence: int) -> str:
    return ("+" if pence > 0 else "") + format_gbp(pence)


def _table(headings: list, rows: list) -> str:
    """Every cell is escaped here; the first column is text and the rest figures."""
    def row(tag, cells):
        return "<tr>%s</tr>" % "".join(
            "<%s%s>%s</%s>" % (tag, ' class="n"' if i else "", html.escape(str(cell)), tag)
            for i, cell in enumerate(cells))
    return "<table>%s%s</table>" % (row("th", headings), "".join(row("td", cells) for cells in rows))


def render_html(data: dict) -> str:
    title = "%s to %s" % (_day(data["start"]), _day(data["end"]))
    percent = "" if data["change_percent"] is None else " (%+.1f%%)" % data["change_percent"]
    parts = [
        "<h1>Finance report</h1>", '<p class="muted">%s</p>' % html.escape(title),
        '<p class="hint muted">Press Ctrl+P (Cmd+P on a Mac) to print or save as PDF.</p>',
        "<h2>Net worth</h2>",
        '<p class="figure">%s</p>' % html.escape(format_gbp(data["net_end_pence"])),
        "<p>%s</p>" % html.escape("Change %s%s, from %s" % (
            _signed(data["change_pence"]), percent, format_gbp(data["net_start_pence"]))),
    ]
    if data["starts_empty"]:
        parts.append("<p>There were no balances yet on the start date, so the change counts from £0.</p>")
    if data["by_type"]:
        parts += ["<h2>By type</h2>", _table(["Type", "Start", "End", "Change"], [
            [TYPE_NAMES[r["type"]] + (" (owed)" if r["type"] in LIABILITY_TYPES else ""),
             format_gbp(r["start_pence"]), format_gbp(r["end_pence"]), _signed(r["change_pence"])]
            for r in data["by_type"]])]
    else:
        parts.append("<p>No balances recorded by the end of this period.</p>")
    if data["biggest_movers"]:
        parts += ["<h2>Biggest movers</h2>", _table(["Account", "Effect on net worth"], [
            [m["name"], _signed(m["change_pence"])] for m in data["biggest_movers"]])]
    used = data["isa"]
    parts += ["<h2>Debts, investments and ISA</h2>", _table(["", "Amount"], [
        ["Debts paid down (negative means they grew)", format_gbp(data["debt_reduced_pence"])],
        ["Price changes on holdings you have now", _signed(data["investment_gain_pence"])],
        ["ISA allowance used, %s" % used["tax_year"], format_gbp(used["used_pence"])],
        ["ISA allowance left", format_gbp(used["remaining_pence"])]])]
    if data["goals"]:
        parts += ["<h2>Goals today</h2>", _table(["Goal", "Amount", "By", "On track"], [
            [g["name"], format_gbp(g["amount_pence"]), _day(g["target_date"]),
             "Yes" if g["on_track"] else "Not yet"] for g in data["goals"]])]
    if data["reminders"]:
        parts += ["<h2>Coming up</h2>", _table(["What", "When"], [
            [r["text"], _day(r["date"])] for r in data["reminders"]])]
    parts.append('<p class="muted">Figures come from the balances you entered. '
                 "Goals rest on assumptions, not forecasts. This is not financial or tax advice.</p>")
    return ('<!doctype html>\n<html lang="en-GB"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            "<title>Finance report %s</title><style>%s</style></head><body>%s</body></html>"
            % (html.escape(title), _STYLE, "".join(parts)))


def from_query(conn, query: dict, today: str) -> dict:
    """Builds from ?preset= or ?from=&to=."""
    if query.get("preset"):
        start, end = preset(conn, query["preset"], today)
    else:
        start, end = query.get("from"), query.get("to")
    return build(conn, start, end, today)
