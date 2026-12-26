"""UK take-home pay from one job. An estimate, not tax advice.

Rates are for 2026/27, checked on 25 December 2026 against:
  https://www.gov.uk/guidance/rates-and-thresholds-for-employers-2026-to-2027
  https://www.gov.uk/scottish-income-tax
  https://www.gov.uk/repaying-your-student-loan/what-you-pay
To update for a new tax year, change the figures here and in tests/test_tax.py.
"""

BASE_YEAR = 2026  # the tax year starting in April of this year
REGIONS = ("england", "wales", "northern_ireland", "scotland")
PENSION_TYPES = ("salary_sacrifice", "net_pay", "relief_at_source")

# Pounds a year. Bands are of taxable income, after the Personal Allowance: (up to, rate %).
PERSONAL_ALLOWANCE = 12_570
TAPER_FROM = 100_000  # the allowance falls by 1 for every 2 above this
UK_BANDS = ((37_700, 20), (125_140, 40), (None, 45))  # Wales sets its own rates, currently the same
SCOTTISH_BANDS = ((3_967, 19), (16_956, 20), (31_092, 21), (62_430, 42), (125_140, 45), (None, 48))
NI_FROM, NI_UPPER = 12_570, 50_270
NI_MAIN, NI_ABOVE = 0.08, 0.02
LOANS = {"plan1": 26_900, "plan2": 29_385, "plan4": 33_795, "plan5": 25_000}
LOAN_RATE = 0.09
POSTGRADUATE_FROM, POSTGRADUATE_RATE = 21_000, 0.06
BASIC_RELIEF = 0.20  # what a pension provider claims back under relief at source

# Later years, for pay rises. UK bands are fixed by law to April 2031. Holding the Scottish ones
# as long, and raising everything with inflation after that, is this app's assumption.
BANDS_HELD_TO = 2030
LOANS_HELD_TO = {"plan1": 2026, "plan2": 2029, "plan4": 2026, "plan5": 2026}  # plan 2: to April 2030
# From April 2029 only the first 2,000 of salary sacrifice a year is free of National Insurance.
SACRIFICE_CAP_FROM, SACRIFICE_CAP = 2029, 2_000


def band_scale(tax_year: int, inflation: float) -> float:
    """How far the bands have risen by a tax year."""
    return (1 + inflation) ** max(0, tax_year - BANDS_HELD_TO)


def income_tax(taxed: float, region: str, scale: float = 1.0) -> float:
    """On a year's pay or pension in pounds, after any pension that comes out before tax."""
    allowance = PERSONAL_ALLOWANCE * scale
    allowance -= min(allowance, max(0.0, taxed - TAPER_FROM * scale) / 2)
    left = max(0.0, taxed - allowance)
    total = below = 0.0
    for top, rate in SCOTTISH_BANDS if region == "scotland" else UK_BANDS:
        upper = left if top is None else min(left, top * scale)
        total += max(0.0, upper - below) * rate / 100
        below = max(below, upper)
    return total


def _national_insurance(month: float, scale: float) -> float:
    start, upper = NI_FROM * scale / 12, NI_UPPER * scale / 12
    return max(0.0, min(month, upper) - start) * NI_MAIN + max(0.0, month - upper) * NI_ABOVE


def _loan(month: float, start: float, rate: float) -> int:
    """A month's repayment, rounded down to a whole pound as payroll does."""
    return int(max(0.0, month - start / 12) * rate + 1e-9)


def take_home(salary_pence: int, bonus_pence: int = 0, pension_percent: float = 0.0,
              pension_type: str = "salary_sacrifice", region: str = "england", loan_plan: str = None,
              postgraduate: bool = False, tax_year: int = BASE_YEAR, inflation: float = 0.0) -> dict:
    """A year's pay, in pence. Paid monthly, with any bonus in one of the months.

    The pension is a percentage of salary, not bonus. For relief at source the percentage
    includes the tax relief, so less than that leaves your pay.
    """
    salary, bonus = salary_pence / 100, bonus_pence / 100
    scale = band_scale(tax_year, inflation)
    thresholds = {plan: LOANS[plan] * (1 + inflation) ** max(0, tax_year - held)
                  for plan, held in LOANS_HELD_TO.items()}

    pension = salary * pension_percent / 100
    sacrificed = pension if pension_type == "salary_sacrifice" else 0.0
    if tax_year >= SACRIFICE_CAP_FROM:
        sacrificed = min(sacrificed, SACRIFICE_CAP)
    insured = (salary - sacrificed) / 12  # a normal month's pay for National Insurance and loans

    before_tax = 0.0 if pension_type == "relief_at_source" else pension
    tax = income_tax(salary + bonus - before_tax, region, scale)
    insurance = 11 * _national_insurance(insured, scale) + _national_insurance(insured + bonus, scale)
    loans = {"plan": (thresholds[loan_plan], LOAN_RATE)} if loan_plan else {}
    if postgraduate:
        loans["postgraduate"] = (POSTGRADUATE_FROM, POSTGRADUATE_RATE)
    repaid = {name: 11 * _loan(insured, *terms) + _loan(insured + bonus, *terms) for name, terms in loans.items()}
    loan = sum(repaid.values())
    paid = pension * (1 - BASIC_RELIEF) if pension_type == "relief_at_source" else pension

    result = {"gross_pence": salary_pence + bonus_pence, "tax_pence": round(tax * 100),
              "insurance_pence": round(insurance * 100), "loan_pence": loan * 100,
              "loans_pence": {name: pounds * 100 for name, pounds in repaid.items()},
              "pension_paid_pence": round(paid * 100),     # what leaves your pay
              "pension_saved_pence": round(pension * 100)}  # what reaches the pension
    result["take_home_pence"] = result["gross_pence"] - sum(
        result[key] for key in ("tax_pence", "insurance_pence", "loan_pence", "pension_paid_pence"))
    return result
