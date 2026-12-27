"""A made-up year of someone's money, for trying the app. Fixed figures, no randomness."""
import datetime
import threading

from . import accounts, csvio, debt, holdings, isa, notes, pension, pots, recurring, targets

MONTHS = 12
_KEY = "sample_mode"
_LOCK = threading.Lock()  # a double click must not load it twice
_YOUR_DATA = ("accounts", "pots", "targets", "notes")
_MESSAGE = "Sample data can only be loaded into an empty app"


def is_active(conn) -> bool:
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (_KEY,)).fetchone()
    return bool(row) and row[0] == "1"


def _months_before(day: datetime.date, months: int) -> datetime.date:
    year, month = divmod(day.year * 12 + day.month - 1 - months, 12)
    return datetime.date(year, month + 1, min(day.day, 28))


def load(conn, today: str) -> None:
    with _LOCK:
        # Leaving sample mode wipes everything, so anything of the user's, even deleted, blocks it.
        used = any(conn.execute("SELECT 1 FROM %s LIMIT 1" % table).fetchone() for table in _YOUR_DATA)
        plans = conn.execute("SELECT 1 FROM settings WHERE key IN "
                             "('retirement_plan', 'allocation_target', 'income_plan', 'scenarios', 'events')")
        if used or plans.fetchone():
            raise ValueError(_MESSAGE)
        with conn:  # flagged first, so a half-loaded app can still be left
            conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, '1')", (_KEY,))
        try:
            _fill(conn, datetime.date.fromisoformat(today))
        except BaseException:
            conn.rollback()
            csvio.reset(conn)
            raise


def _fill(conn, today: datetime.date) -> None:
    dates = [_months_before(today, back).isoformat() for back in range(MONTHS - 1, 0, -1)]
    dates.append(today.isoformat())

    def account(name, kind, provider, start=None, step=0):
        made = accounts.create_account(conn, name, kind, provider)
        if start is not None:  # pounds, changing by the same step each month
            with conn:
                for i, date in enumerate(dates):
                    accounts.upsert_balance(conn, made, date, (start + i * step) * 100)
        return made

    current = account("Everyday account", "current_savings", "Example Bank", 2100, 45)
    cash = account("Cash ISA", "cash_isa", "Example Building Society", 6200, 260)
    stocks = account("Stocks and shares ISA", "stocks_isa", "Example Invest")
    work = account("Workplace pension", "pension", "Example Pensions", 28000, 620)
    card = account("Credit card", "credit_card", "Example Card", 1450, -60)
    mortgage = account("Mortgage", "mortgage", "Example Bank", 182000, -420)
    home = account("Home", "property", "", 240000, 600)

    fund = holdings.create(conn, stocks, "Example global fund", "fund", 120, 9_600_00)
    gold = holdings.create(conn, stocks, "Gold coins", "gold", 4, 6_000_00, "coins")
    for i, date in enumerate(dates):
        holdings.record_prices(conn, date, {fund: str(85 + i), gold: str(1700 + 25 * i)})

    pension.set_employer_contribution(conn, work, 250_00)
    debt.set_terms(conn, card, 0.229, 120_00, credit_limit_pence=4_000_00,
                   due_day=(today + datetime.timedelta(days=5)).day, today=today.isoformat())
    debt.set_terms(conn, mortgage, 0.045, 1_050_00, term_months=276)
    accounts.link_mortgage(conn, home, mortgage)

    for back, pounds in ((5, 1000), (2, 500), (0, 200)):  # one today, for April
        isa.add_contribution(conn, cash, _months_before(today, back).isoformat(), pounds * 100)
    recurring.create(conn, stocks, 200_00, 1, _months_before(today, 6).isoformat())
    recurring.apply_due(conn, today.isoformat())

    holiday = pots.create_pot(conn, "Holiday", 3_000_00, _months_before(today, -9).isoformat(), current)
    pots.add_to_pot(conn, holiday, 900_00)
    targets.create(conn, "Sample goal", 200_000_00, _months_before(today, -60).isoformat())
    notes.create(conn, "Sample note: the Cash ISA fixed rate ends soon", cash,
                 (today + datetime.timedelta(days=21)).isoformat())


def exit(conn) -> None:
    if not is_active(conn):
        raise ValueError("The app is not showing sample data")
    csvio.reset(conn)
