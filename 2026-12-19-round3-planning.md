# Round 3: Pensions, Retirement, Recurring Contributions, Allocation and Reminders Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add pension specifics (employer contributions, annual allowance), a retirement drawdown planner that includes the state pension, recurring contributions, an asset allocation view with optional targets, and notes with reminders.

**Architecture:** New pure modules (`pension`, `recurring`, `retirement`, `allocation`, `notes`, `reminders`) on top of the existing portfolio projection. Recurring rules are applied when the app starts and when the check-in opens, and they feed both the ISA and pension trackers and the projections. The retirement planner takes the portfolio projection to the retirement date, then simulates spending from the pot.

**Tech Stack:** Unchanged (Python stdlib, SQLite, vanilla JS, vendored Chart.js).

**Spec:** `docs/superpowers/specs/2026-12-17-finance-tracker-design.md`, extended by the check-in plan and Rounds 1 and 2. **Prerequisite:** Rounds 1 and 2 are done (migration version 3, `portfolio.project_portfolio`, `assumptions`, `holdings`, `debt`, `checkin`, `settings`). **Read the existing code first** and follow its conventions.

## Global Constraints

- Python standard library only; no new runtime dependencies; works offline.
- Money is integer pence; rates are decimals in storage and percentages at the API and UI.
- This is not tax or financial advice: the pension, retirement and allocation screens say so. State pension amounts, the pension annual allowance and the state pension age are user-editable settings; I do not hardcode benefit rates. Defaults: allowance `6000000` pence (£60,000), state pension age `67`, state pension `0` (the UI links the user to the government's state pension forecast to fill it in).
- Retirement figures are shown in today's money; the model ignores tax, tapered allowance and carry-forward, and assumes the state pension rises with inflation. The UI lists these simplifications.
- Migration version 4 creates every new table and column in this plan; idempotent; existing data untouched.
- All existing tests keep passing: `python -m unittest discover -s tests -v`.

## Review Focus

- Retirement planner with no date of birth or no settings (`configured: false`), retirement age already passed, spending larger than any pot, and a state pension age earlier than the retirement age. (Task 3)
- A recurring rule on day 31 (clamped to 28), applied twice (idempotent), started years ago (bounded backfill), ended, or soft-deleted. (Task 2)
- Pension allowance across the 5 April boundary, and employer versus employee contributions counted together. (Task 1)
- Allocation with no assets, with only debts, and with a holding priced at zero; percentages always total 100 (within rounding) or the list is empty. (Task 4)
- Reminders: overdue items still show, done or deleted ones do not, and the "tax year ends 5 April" reminder picks the right year in January to April and after April. (Task 5)
- Upgrading a version-3 database with real data to version 4 loses nothing. (Task 1)

---

### Task 1: Pension terms, pension contributions, annual allowance, migration

**Files:**
- Create: `finance/pension.py`, `tests/test_pension.py`
- Modify: `finance/migrate.py` (version 4), `finance/assumptions.py`, `finance/portfolio.py`, `finance/isa.py` (reuse `tax_year_label`), `finance/api.py`

**Interfaces:**
- Produces:
  - Migration version 4 creates `pension_terms(account_id INTEGER PRIMARY KEY REFERENCES accounts(id), employer_monthly_pence INTEGER NOT NULL DEFAULT 0)`; adds `source TEXT NOT NULL DEFAULT 'employee'` to `contributions`; creates `recurring`, `notes` (defined in Tasks 2 and 5, created here so there is only one migration); idempotent.
  - `pension.set_employer_contribution(conn, account_id: int, monthly_pence: int) -> None` (pension accounts only, `monthly_pence >= 0`, else `ValueError`); `pension.get_employer_contribution(conn, account_id: int) -> int`.
  - `pension.add_contribution(conn, account_id: int, date: str, pence: int, source: str = "employee") -> None` (pension accounts only; `source` is `employee` or `employer`).
  - `pension.allowance_summary(conn, tax_year: str) -> dict` returns `{"tax_year", "allowance_pence", "used_pence", "remaining_pence", "over_allowance": bool, "employee_pence", "employer_pence"}`; the allowance comes from the setting `pension_annual_allowance_pence` (default `6000000`).
  - `assumptions.total_monthly_pence(conn, account_id: int) -> int` returns saved contribution plus employer contribution; `portfolio.project_portfolio` uses it instead of the bare saved contribution.
- Routes: `GET/PUT /api/accounts/<id>/pension` (PUT body `{"employer_monthly": "200"}`), `POST /api/accounts/<id>/pension-contributions` (body `{date, amount, source}`), `GET /api/pension?tax_year=`; settings accept `pension_annual_allowance` (pounds text).

- [ ] **Step 1: Write failing tests:** version-3 to version-4 upgrade keeps rows, twice harmless; employer £200/month on a 0% pension adds £2,400 to the portfolio over 1 year; a contribution on `2026-04-05` is excluded from `2026/27`; £40,000 employee plus £25,000 employer gives `over_allowance True`, `remaining_pence 0`; adding a pension contribution to a current account raises `ValueError`; `source "boss"` raises `ValueError`.
- [ ] **Step 2:** Run the tests; expected FAIL.
- [ ] **Step 3: Implement** as specified (reuse `isa.tax_year_label` for the tax year).
- [ ] **Step 4:** Run the tests; expected PASS. Start the app on your real database and confirm nothing was lost.
- [ ] **Step 5:** `git add -A && git commit -m "pension terms, contributions, allowance tracker, migration v4"`.

### Task 2: Recurring contributions

**Files:**
- Create: `finance/recurring.py`, `tests/test_recurring.py`
- Modify: `finance/assumptions.py`, `finance/checkin.py`, `server.py` (apply on startup), `finance/api.py`

**Interfaces:**
- Produces (table `recurring(id INTEGER PRIMARY KEY, account_id INTEGER NOT NULL REFERENCES accounts(id), monthly_pence INTEGER NOT NULL, day_of_month INTEGER NOT NULL, start_date TEXT NOT NULL, end_date TEXT NULL, last_applied TEXT NULL, source TEXT NOT NULL DEFAULT 'employee', deleted_at TEXT NULL)` from Task 1):
  - `recurring.create(conn, account_id: int, monthly_pence: int, day_of_month: int, start_date: str, end_date: str | None = None, source: str = "employee") -> int` (`day_of_month` clamped to `1..28`; amount > 0).
  - `recurring.due_dates(start_date: str, last_applied: str | None, today: str, day_of_month: int, end_date: str | None = None) -> list[str]` pure; dates strictly after `last_applied` (or from `start_date` when none) up to and including `today` and `end_date`; at most 120 dates.
  - `recurring.apply_due(conn, today: str) -> int` for each active rule records the due dates as contributions for ISA and pension accounts (through the existing ISA and pension contribution functions, with the rule's `source`), updates `last_applied`, returns the number of contributions created; rules on other account types create none but are still stored; idempotent.
  - `recurring.list_rules(conn, account_id: int | None = None) -> list[dict]`, `delete` and `restore` (soft).
  - `recurring.suggested_balance(conn, account_id: int, today: str) -> dict | None` returns `{"suggested_pence", "added_pence", "since"}`: the latest snapshot plus recorded contributions dated after it; `None` when the account has no snapshot or no contributions since.
  - `assumptions.total_monthly_pence` (Task 1) now uses the sum of the account's active `employee` rules instead of the saved contribution when at least one exists, then adds the employer contribution.
  - `checkin.rows` entries gain `suggested_pence: int | None` and `suggested_added_pence: int | None`; `apply_due` runs at server start and at the start of `GET /api/checkin`.
- Routes: `GET/POST /api/recurring`, `DELETE /api/recurring/<id>`, `POST /api/recurring/<id>/restore`.

- [ ] **Step 1: Write failing tests:** a rule on day 5 starting `2026-01-05` applied on `2026-04-10` creates exactly 4 contributions and a second run creates 0; day 31 is stored as 28; a rule ending `2026-02-28` creates 2; a rule started 15 years ago creates at most 120; a rule on a current account creates no contributions but changes `total_monthly_pence`; `suggested_balance` for a £1,000 snapshot and £250 contributed after it is £1,250 with `added_pence 25000`; a soft-deleted rule is ignored.
- [ ] **Step 2:** Run the tests; expected FAIL.
- [ ] **Step 3: Implement** as specified.
- [ ] **Step 4:** Run the tests; expected PASS.
- [ ] **Step 5:** `git add -A && git commit -m "recurring contributions"`.

### Task 3: Retirement planner

**Files:**
- Create: `finance/retirement.py`, `tests/test_retirement.py`
- Modify: `finance/portfolio.py` (optional filter), `finance/api.py`

**Interfaces:**
- Consumes: `portfolio.project_portfolio`, `assumptions.get`, `accounts.list_accounts`.
- Produces:
  - `portfolio.project_portfolio(...)` gains `include_types: set[str] | None = None`; when given, only asset accounts of those types are projected and liabilities are excluded.
  - `retirement.LIQUID_TYPES = {"current_savings", "cash_isa", "stocks_isa", "lifetime_isa", "pension", "stock_plan", "other_holding"}` (property and debts are excluded from the retirement pot).
  - `retirement.drawdown(start_pot_pence: int, annual_rate: float, annual_spending_today_pence: int, state_pension_today_pence: int, state_pension_start_month: int, inflation: float, months: int, start_offset_months: int = 0) -> dict` simulates month by month from retirement: `balance = balance * (1 + rate/12) - withdrawal`, where `withdrawal = max(0, spending - (state_pension if month >= state_pension_start_month else 0)) / 12 * (1 + inflation) ** ((start_offset_months + month) / 12)`; returns `{"series": [{"month": int, "balance_pence": int}], "depleted_month": int | None}` (balance floors at 0).
  - `retirement.blended_rate(conn, types: set[str]) -> float` current-balance-weighted average of saved rates (default rate when the pot is zero).
  - `retirement.get_plan(conn) -> dict | None` and `retirement.set_plan(conn, date_of_birth: str, retire_age: int, annual_spending_pence: int, state_pension_annual_pence: int = 0, state_pension_age: int = 67, plan_to_age: int = 95) -> None` stored in `settings` (validate `date_of_birth` is a past date, `retire_age` 40..80, `plan_to_age` > `retire_age`, else `ValueError`).
  - `retirement.run(conn, today: str, inflation: float) -> dict` returns `{"configured": False}` without a plan; otherwise `{"configured": True, "months_to_retirement", "pot_at_retirement_pence", "pot_at_retirement_today_pence", "depleted_age": float | None, "lasts_to_plan_age": bool, "series": [{"age": float, "balance_today_pence": int}], "state_pension_start_age", "sustainable_income_today_pence"}`. The pot is the liquid-type portfolio projection (inflation 0, contributions stopped at retirement) at the retirement month; `sustainable_income_today_pence` is 4% of `pot_at_retirement_today_pence` and is labelled illustrative; `series` is deflated to today's money.
- Routes: `GET /api/retirement`, `PUT /api/retirement/settings` (body with the plan fields; `state_pension` and `spending` as pounds text, ages as integers).

- [ ] **Step 1: Write failing tests:** `drawdown(12000000, 0.0, 1200000, 0, 0, 0.0, 300)` has `depleted_month == 120`; with `state_pension_today_pence 600000` from month 0 it depletes at month 240; a state pension starting at month 60 depletes earlier than one starting at month 0; inflation 3% depletes sooner than 0%; zero spending gives `depleted_month None`; a £1,000,000 pot at 5% with £12,000 spending never depletes in 300 months; `run` without a plan returns `{"configured": False}`; a retire age already reached gives `months_to_retirement == 0`; a date of birth in the future raises `ValueError`; `include_types` excludes a mortgage and a property from the projected pot.
- [ ] **Step 2:** Run the tests; expected FAIL.
- [ ] **Step 3: Implement** as specified; age is computed from the date of birth in months.
- [ ] **Step 4:** Run the tests; expected PASS.
- [ ] **Step 5:** `git add -A && git commit -m "retirement planner"`.

### Task 4: Asset allocation

**Files:**
- Create: `finance/allocation.py`, `tests/test_allocation.py`
- Modify: `finance/api.py`

**Interfaces:**
- Produces:
  - `allocation.CLASSES = ["Cash", "Investments", "Pension", "Property", "Gold & other"]`.
  - `allocation.summarise(conn) -> dict` returns `{"total_pence", "debt_pence", "classes": [{"class", "pence", "percent"}]}`: `current_savings` and `cash_isa` count as Cash; `stocks_isa`, `lifetime_isa` and `stock_plan` as Investments; `pension` as Pension; `property` as Property; `other_holding` as Gold & other; for accounts with holdings each holding goes by its kind (`fund` and `share` → Investments, or Pension inside a pension account; `cash` → Cash; `gold` and `other` → Gold & other); liabilities are excluded and totalled in `debt_pence`; percents are rounded to one decimal and the largest class absorbs rounding so they total 100.0; `classes` is empty with no assets.
  - `allocation.get_target(conn) -> dict[str, float] | None`, `allocation.set_target(conn, target: dict[str, float]) -> None` (keys must be in `CLASSES`, total 100 within 0.01, else `ValueError`), `allocation.compare(conn) -> list[dict]` each `{"class", "percent", "target_percent", "diff_pence"}` where `diff_pence = actual - target * total / 100`.
- Routes: `GET /api/allocation`, `PUT /api/allocation/target`.

- [ ] **Step 1: Write failing tests:** £1,000 current, a stocks ISA with a £600 fund and £400 gold holding, a £2,000 pension and £10,000 property give classes Cash £1,000, Investments £600, Gold & other £400, Pension £2,000, Property £10,000, percents totalling 100.0; a £5,000 mortgage is excluded from percents and appears in `debt_pence`; an empty database returns an empty `classes`; a target of 60/20 (total 80) raises `ValueError`; `diff_pence` is correct for a 50% target on a £2,000 total with £1,500 in that class (`+50000`).
- [ ] **Step 2:** Run the tests; expected FAIL.
- [ ] **Step 3: Implement** as specified.
- [ ] **Step 4:** Run the tests; expected PASS.
- [ ] **Step 5:** `git add -A && git commit -m "asset allocation"`.

### Task 5: Notes and reminders

**Files:**
- Create: `finance/notes.py`, `finance/reminders.py`, `tests/test_notes.py`
- Modify: `finance/api.py`

**Interfaces:**
- Produces (table `notes(id INTEGER PRIMARY KEY, account_id INTEGER NULL REFERENCES accounts(id), text TEXT NOT NULL, remind_on TEXT NULL, done INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, deleted_at TEXT NULL)` from Task 1):
  - `notes.create(conn, text: str, account_id: int | None = None, remind_on: str | None = None) -> int` (text 1 to 500 characters), `notes.list(conn, account_id: int | None = None) -> list[dict]`, `notes.set_done(conn, note_id: int, done: bool) -> None`, `notes.delete` and `notes.restore` (soft).
  - `reminders.upcoming(conn, today: str, within_days: int = 30) -> list[dict]` each `{"kind": "note" | "isa_year_end" | "checkin_due", "text", "date", "account_id", "days_until"}`, sorted by `date`: notes not done or deleted with `remind_on <= today + within_days` (overdue included, negative `days_until`); `isa_year_end` when the next 5 April is within 60 days and ISA allowance remains (text names the amount left); `checkin_due` when `checkin.days_since_update` is over 28.
- Routes: `GET/POST /api/notes`, `PUT /api/notes/<id>` (done flag), `DELETE /api/notes/<id>`, `POST /api/notes/<id>/restore`, `GET /api/reminders`.

- [ ] **Step 1: Write failing tests:** a note due yesterday is returned with `days_until == -1`; a done note and a deleted note are not; a note due in 45 days is excluded by the 30-day window; on `2027-02-01` with £5,000 ISA allowance used out of £20,000 an `isa_year_end` reminder dated `2027-04-05` is returned and on `2026-06-01` none is; on `2027-04-20` the ISA year-end date is `2028-04-05` and is outside 60 days so none is returned; 501-character text raises `ValueError`.
- [ ] **Step 2:** Run the tests; expected FAIL.
- [ ] **Step 3: Implement** as specified.
- [ ] **Step 4:** Run the tests; expected PASS.
- [ ] **Step 5:** `git add -A && git commit -m "notes and reminders"`.

### Task 6: Front end

**Files:**
- Modify: `static/app.js`, `static/index.html`, `static/style.css`, `static/icons.js`

**Interfaces:**
- Consumes: every endpoint above.

- [ ] **Step 1: Pension accounts:** a Pension panel on the account page with employer monthly contribution, "Add contribution" (employee or employer), and an allowance ring with used, remaining and an over-allowance warning ("not tax advice").
- [ ] **Step 2: Recurring:** on ISA, pension and other accounts, a "Regular payments" list with an add form (amount, day of month, start date, optional end date) and delete with Undo; the check-in row shows a hint "≈ £X, including £Y added since last time" when `suggested_pence` is present (a hint only; the box keeps last balance as before).
- [ ] **Step 3: Retirement screen** (`#/retirement`, new nav item): setup form (date of birth, retire age, yearly spending in today's money, state pension per year with a link to the government forecast page, state pension age, plan-to age); result card ("Pot at retirement £X (£Y in today's money)", "Money lasts to age N" or "Lasts past 95"), a chart of the pot in today's money by age with the depletion age marked, the illustrative 4% income, and the list of simplifications. Not configured shows only the setup form. Verify: £120,000 pot, £12,000 spending, no state pension, retiring now: depletion at about age +10.
- [ ] **Step 4: Allocation screen** (`#/allocation`): donut chart with the five classes, legend with amounts and percents, debts shown separately, optional target editor with a clear "£X over / under" per class.
- [ ] **Step 5: Notes and reminders:** notes list on the account page (add with optional reminder date and "remind me 30/60/90 days before" shortcuts for a chosen date), mark done, delete with Undo; a "Coming up" card on the Dashboard listing `reminders` with overdue items highlighted by an icon and text, not colour alone.
- [ ] **Step 6: Verify by hand** with empty data and with sample figures in both themes; run all tests (expected PASS); `git add -A && git commit -m "front end for pensions, retirement, allocation, reminders"`.

---

## Self-review notes

- Coverage: pension specifics (T1, T6), state pension and drawdown (T3, T6), recurring contributions with check-in hints (T2, T6), allocation with targets (T4, T6), notes and reminders including fixed-rate end dates as dated notes (T5, T6).
- Calls I made: benefit and allowance numbers are settings, not hardcoded; retirement pot excludes property and debts; blended rate is balance-weighted; state pension assumed to rise with inflation; "fixed rate ends" is a dated note with reminder shortcuts rather than a special field.
