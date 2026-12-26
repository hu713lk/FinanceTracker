"""Average monthly spending from bank and card statements.

The transactions are read and forgotten. Only a choice of category for a shop or payee is saved.
"""
import collections
import csv
import datetime
import io
import re

from . import saved
from .money import parse_pence

KEY = "spending_rules"
NOT_SPENDING = "Not spending"
_MONTH_DAYS = 365.25 / 12
_FEWEST_DAYS = 21
_MOST_FILES = 24
_MOST_PAYEES = 150

# First match wins, so the narrower ones come first. Matched against whole words.
_KEYWORDS = (
    (NOT_SPENDING, "transfer|savings|isa|mortgage|credit card|amex payment|american express|payment received|"
                   "direct debit payment|vanguard|trading 212|hargreaves|aj bell|freetrade|moneybox|nutmeg|"
                   "premium bonds|ns i|pension|student loan|loan|round up|pot"),
    ("Eating out", "uber eats|deliveroo|just eat|mcdonalds|mcdonald s|kfc|burger king|nandos|nando s|greggs|"
                   "starbucks|costa|pret|caffe nero|subway|dominos|domino s|pizza|restaurant|cafe|coffee|pub|bar|"
                   "wetherspoon|wagamama|five guys|takeaway|bakery"),
    ("Groceries", "tesco|sainsbury|sainsburys|sainsbury s|asda|aldi|lidl|morrisons|waitrose|ocado|iceland|"
                  "co op|coop|m s food|marks spencer food|spar|farmfoods|supermarket"),
    ("Travel", "airbnb|booking com|hotel|premier inn|travelodge|easyjet|ryanair|british airways|jet2|expedia|"
               "airways|airlines|eurostar"),
    ("Transport", "tfl|uber|bolt|trainline|railway|rail|lner|gwr|bus|stagecoach|arriva|shell|bp|esso|texaco|"
                  "petrol|fuel|parking|ringgo|dvla|taxi|national express"),
    ("Home", "rent|council tax|letting|ikea|dunelm|b q|screwfix|wickes|homebase|argos"),
    ("Bills", "british gas|octopus|edf|e on|eon|ovo|scottish power|sse|thames water|water|severn trent|bt|sky|"
              "virgin media|vodafone|ee|o2|three|giffgaff|voxi|talktalk|plusnet|tv licence|tv licensing|"
              "insurance|aviva|admiral|direct line|broadband|energy"),
    ("Health", "boots|superdrug|pharmacy|chemist|dentist|dental|optician|specsavers|vision express|gym|"
               "puregym|the gym|nuffield|bupa"),
    ("Fun", "netflix|spotify|disney|amazon prime|prime video|apple com bill|cinema|odeon|vue|cineworld|steam|"
            "playstation|xbox|nintendo|ticketmaster|theatre|youtube|audible"),
    ("Shopping", "amazon|ebay|etsy|vinted|asos|next|zara|h m|primark|john lewis|marks spencer|tk maxx|currys|"
                 "apple|paypal|temu|shein|sports direct|jd sports|waterstones"),
    ("Cash", "cash|atm|cashpoint|withdrawal"),
)
OTHER = "Other"
CATEGORIES = [name for name, _ in _KEYWORDS if name != NOT_SPENDING] + [OTHER, NOT_SPENDING]
_PATTERNS = [(name, re.compile(r"\b(?:%s)\b" % words)) for name, words in _KEYWORDS]

_DATE = ("date", "transaction date", "posted date", "completed date", "started date", "date posted")
_TEXT = ("description", "transaction description", "merchant", "name", "counter party", "counterparty", "payee",
         "details", "narrative", "transaction", "reference", "memo")
_AMOUNT = ("amount", "amount gbp", "value", "transaction amount", "billing amount")
_OUT = ("paid out", "money out", "debit", "debit amount", "withdrawals", "out", "amount out")
_IN = ("paid in", "money in", "credit", "credit amount", "deposits", "in", "amount in")
_FORMATS = ("%d/%m/%Y", "%Y-%m-%d", "%d/%m/%y", "%d-%m-%Y", "%d %b %Y", "%d %B %Y", "%d-%b-%Y", "%d %b %y",
            "%d-%b-%y", "%Y/%m/%d", "%d.%m.%Y")


def _date(text: str):
    text = text.strip()
    text = re.split(r"[T ](?=\d{1,2}:)", text)[0].strip()  # some banks add the time
    for pattern in _FORMATS:
        try:
            return datetime.datetime.strptime(text, pattern).date()
        except ValueError:
            pass
    return None


def _pence(text: str):
    """None when empty. Banks write £, commas, brackets and trailing minus signs."""
    text = text.replace("£", "").replace("GBP", "").replace("\u2212", "-").replace(" ", "").strip()
    if not text or text in ("-", "--"):
        return None
    if text.startswith("(") and text.endswith(")"):
        text = "-" + text[1:-1]
    if text.endswith("-"):
        text = "-" + text[:-1]
    return parse_pence(text.replace("+", ""))


def _heading(cell: str) -> str:
    return re.sub(r"[^a-z]+", " ", cell.lower()).strip()


def _columns(rows: list):
    """(index of the first transaction, date, description, amount, out, in), as column numbers or None."""
    def at(headings, names):
        return next((headings.index(name) for name in names if name in headings), None)

    for index, row in enumerate(rows[:30]):  # some banks put account details above the headings
        headings = [_heading(cell) for cell in row]
        date, text = at(headings, _DATE), at(headings, _TEXT)
        amount, out, into = at(headings, _AMOUNT), at(headings, _OUT), at(headings, _IN)
        if date is not None and text is not None and (amount is not None or out is not None):
            return index + 1, date, text, None if out is not None else amount, out, into
    # No headings at all: date, description, amount.
    if rows and len(rows[0]) >= 3 and _date(rows[0][0]):
        return 0, 0, 1, 2, None, None
    raise ValueError("Could not find the date, description and amount columns in that file")


def _read(text: str, sign: str) -> tuple:
    """([(date, description, pence spent)], rows that could not be read). Money in is negative."""
    if not isinstance(text, str):
        raise ValueError("Choose a CSV file")
    try:
        rows = [row for row in csv.reader(io.StringIO(text.lstrip("\ufeff"), newline="")) if any(c.strip() for c in row)]
    except csv.Error:
        raise ValueError("That file could not be read as CSV") from None
    start, date_at, text_at, amount_at, out_at, in_at = _columns(rows)
    found, bad = [], 0
    for row in rows[start:]:
        try:
            day = _date(row[date_at])
            if amount_at is not None:
                pence = _pence(row[amount_at])
            else:
                out = _pence(row[out_at])
                into = _pence(row[in_at]) if in_at is not None else None
                pence = None if out is None and into is None else abs(out or 0) - abs(into or 0)
            if day is None or pence is None:
                raise ValueError
            found.append((day, " ".join(row[text_at].split())[:80], pence))
        except (ValueError, IndexError):
            bad += 1
    if amount_at is not None and found:
        # Bank files show spending as negative and most card files as positive, and it is most of the rows.
        negative = sum(pence < 0 for _, _, pence in found) * 2 >= len(found) if sign == "auto" else sign == "negative"
        if negative:
            found = [(day, description, -pence) for day, description, pence in found]
    return found, bad


def payee(description: str) -> str:
    """The same shop looks different each time, so drop card numbers, dates and references."""
    text = re.sub(r"[^a-z ]+", " ", re.sub(r"\S*\d\S*", " ", description.lower()))
    text = re.sub(r"\b(card payment to|card payment|contactless|direct debit to|direct debit|standing order to|"
                  r"standing order|bill payment to|faster payment to|payment to|purchase|visa|debit card|pos|"
                  r"ltd|limited|plc|gbr|gb|uk|www|on|ref)\b", " ", text)
    return " ".join(text.split()[:3]) or " ".join(description.lower().split())[:40] or "no description"


def _category(name: str, description: str, rules: dict) -> str:
    if name in rules:
        return rules[name]
    plain = " ".join(re.sub(r"[^a-z0-9]+", " ", description.lower()).split())
    return next((category for category, pattern in _PATTERNS if pattern.search(plain)), OTHER)


def set_rule(conn, name: str, category: str) -> None:
    if not isinstance(name, str) or not 0 < len(name) <= 80:
        raise ValueError("Choose a payee")
    if category not in CATEGORIES:
        raise ValueError("Choose a category")
    saved.write(conn, KEY, dict(saved.read(conn, KEY, {}), **{name: category}))


def analyse(conn, files: list, sign: str = "auto") -> dict:
    if not isinstance(files, list) or not 1 <= len(files) <= _MOST_FILES:
        raise ValueError("Choose from 1 to %d files" % _MOST_FILES)
    if sign not in ("auto", "negative", "positive"):
        raise ValueError("Say how spending is written in the file")
    # Statements can overlap, so a transaction counts as often as it does in the file that has it most.
    counts, bad = collections.Counter(), 0
    for text in files:
        rows, unread = _read(text, sign)
        bad += unread
        counts |= collections.Counter(rows)
    if not counts:
        raise ValueError("No transactions could be read from that file")
    first, last = min(day for day, _, _ in counts), max(day for day, _, _ in counts)
    days = (last - first).days + 1
    if days < _FEWEST_DAYS:
        raise ValueError("That covers %d days. Use at least three weeks, and ideally three months or more." % days)

    rules = saved.read(conn, KEY, {})
    totals, times, categories = collections.Counter(), collections.Counter(), {}
    for (day, description, pence), count in counts.items():
        name = payee(description)
        if pence > 0:
            totals[name] += pence * count
            times[name] += count
            categories.setdefault(name, _category(name, description, rules))
    # Money back from somewhere you spend is a refund. Any other money in is not spending.
    for (day, description, pence), count in counts.items():
        name = payee(description)
        if pence < 0 and name in totals:
            totals[name] += pence * count

    months = days / _MONTH_DAYS
    by_category = collections.Counter()
    for name, pence in totals.items():
        by_category[categories[name]] += pence
    monthly = {category: round(pence / months) for category, pence in by_category.items()}
    listed = sorted(totals, key=lambda name: (-totals[name], name))
    return {"first": first.isoformat(), "last": last.isoformat(), "months": round(months, 1),
            "transactions": sum(counts.values()), "unread": bad,
            "monthly_pence": max(0, sum(p for category, p in monthly.items() if category != NOT_SPENDING)),
            "by_category": [{"category": c, "monthly_pence": monthly[c]} for c in CATEGORIES if c in monthly],
            "payees": [{"name": name, "total_pence": totals[name], "times": times[name], "category": categories[name]}
                       for name in listed[:_MOST_PAYEES]],
            "more_payees": max(0, len(listed) - _MOST_PAYEES), "categories": CATEGORIES}
