# Round 1: Portfolio Projections and Goals Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a whole-portfolio projection with what-if scenarios and real-terms (today's money) figures, net worth targets and milestones, and chart time periods.

**Architecture:** Per-account growth assumptions are saved in the database; a new pure `portfolio` module combines every account's projection into one series; a `targets` module judges progress against goals using that series. The front end gains a Portfolio screen, a goal card on the Dashboard, and period buttons on charts.

**Tech Stack:** Unchanged (Python stdlib, SQLite, vanilla JS, vendored Chart.js).

**Spec:** `docs/superpowers/specs/2026-12-17-finance-tracker-design.md`, extended by `docs/superpowers/plans/2026-12-17-checkin-and-polish.md`. **Prerequisite:** that plan is done (it provides `finance/migrate.py` with `PRAGMA user_version` migrations, the `settings` table, soft delete with `deleted_at`, and `finance/defaults.py`). **Read the existing code first** and follow its conventions.

## Global Constraints

- Python standard library only; no new runtime dependencies; works offline.
- Money is integer pence; rates are stored as decimals (`0.05`) but accepted and shown as percentages (`5`) at the API and UI.
- Projections are assumptions, not forecasts: the UI says so on every projection or goal-status screen.
- Credit card balances are held flat in projections in this round (no payoff modelling; that is Round 2) and the UI says so.
- Projection horizon is capped at 60 years (existing rule in `projection.py`).
- "Today's money" uses one global inflation setting (default 2.5%, my assumption) and a `real_terms` on/off setting, both stored in `settings`.
- Existing databases upgrade in place (migration version 2); all existing tests keep passing: `python -m unittest discover -s tests -v`.
- Deleted (soft-deleted) accounts are excluded from every calculation here.

## Review Focus

- No accounts, or only credit cards (negative net worth): Portfolio, Dashboard goal card and milestones show a friendly empty or negative state, no crashes or divide-by-zero. (Tasks 2, 3)
- Target date today or in the past: status still computes (treated as 1 month left) and says so. (Task 3)
- Target already reached or on track: `required_extra_monthly_pence` is 0; unreachable targets return a large finite number or a clear flag, never an infinite loop. (Task 3)
- Account missing saved assumptions: default rate for its type and £0 contribution are used. (Task 1)
- Real terms at 0% inflation, with years 0 and 60. (Tasks 1, 2)
- Period filters (`1y`, `5y`, `all`) with no data in range return an empty list and the chart shows "No data for this period". (Task 4)
- Deleting then restoring an account changes the portfolio total accordingly. (Task 2)

---

### Task 1: Saved assumptions, inflation and real-terms settings

**Files:**
- Create: `tests/test_assumptions.py`
- Modify: `finance/migrate.py` (version 2), `finance/projection.py`, `finance/accounts.py` or a new `finance/assumptions.py`, `finance/api.py` routes, settings handling

**Interfaces:**
- Produces:
  - Migration version 2 creates `account_assumptions(account_id INTEGER PRIMARY KEY REFERENCES accounts(id), annual_rate REAL NOT NULL, monthly_contribution_pence INTEGER NOT NULL DEFAULT 0)` and `targets(id INTEGER PRIMARY KEY, name TEXT NOT NULL, amount_pence INTEGER NOT NULL, target_date TEXT NOT NULL, deleted_at TEXT NULL)`; idempotent.
  - `assumptions.get(conn, account_id: int) -> dict` returns `{"annual_rate": float, "monthly_contribution_pence": int}`, falling back to `defaults.DEFAULT_RATES[type]` and `0`.
  - `assumptions.set(conn, account_id: int, annual_rate: float, monthly_contribution_pence: int) -> None` (rate must be between `-0.99` and `1.0`, else `ValueError`).
  - `projection.project(...)` gains the optional parameter `stop_contributions_after_month: int | None = None`; contributions are zero from that month on.
  - `settings` accepts keys `inflation` (percent, default `2.5`, range 0 to 20) and `real_terms` (`true`/`false`, default `false`); `GET /api/settings` returns them with `theme`.
  - Routes: `GET/PUT /api/accounts/<id>/assumptions` (PUT body `{"annual_rate": 5, "monthly_contribution": "250"}`, rate as percent, contribution via `parse_pence`).

- [ ] **Step 1: Write failing tests:** upgrading a version-1 database to version 2 keeps all rows and twice is harmless; `get` for an account with no row returns the type default rate and `0`; `set` then `get` round-trips; `set` with rate `5.0` (i.e. 500%) raises `ValueError`; `project(100000, 0.0, 10000, 2, stop_contributions_after_month=12)[-1]["balance_pence"] == 220000`; `PUT /api/settings` with `{"inflation": 50}` returns 400 and `{"real_terms": true}` persists.
- [ ] **Step 2:** Run the tests; expected FAIL.
- [ ] **Step 3: Implement** as specified.
- [ ] **Step 4:** Run the tests; expected PASS. Start the app on your real database and confirm nothing was lost.
- [ ] **Step 5:** `git add -A && git commit -m "saved assumptions, inflation and real-terms settings"`.

### Task 2: Portfolio projection with what-ifs

**Files:**
- Create: `finance/portfolio.py`, `tests/test_portfolio.py`
- Modify: `finance/api.py`

**Interfaces:**
- Consumes: `projection.project`, `assumptions.get`, `accounts.list_accounts` (active accounts only, with `type`, `current_pence`, `is_liability`).
- Produces: `portfolio.project_portfolio(conn, years: int, inflation: float = 0.0, rate_shift: float = 0.0, extra_monthly: dict[int, int] | None = None, stop_contributions_after_years: float | None = None) -> dict` returning `{"months": [{"month": int, "net_pence": int}], "start_pence": int, "end_pence": int, "by_type_end": {type: int}}`. Each asset account is projected with its saved assumptions, its rate plus `rate_shift`, plus any `extra_monthly[account_id]` added to its contribution; contributions stop after `stop_contributions_after_years` (converted to months) when given; liabilities are held flat and subtracted; `inflation` deflates every month's total as in `project`. `years` clamped to `0..60`.
- Route: `GET /api/portfolio?years=&rate_shift=&extra=<id>:<amount>,<id>:<amount>&stop_after=&real=0|1`. `rate_shift` and inflation in percent points; `real=1` applies the global inflation setting; the response also lists `assumptions` used per account so the UI can show and edit them.

- [ ] **Step 1: Write failing tests:** two accounts (£1,000 at 0% with £100/month, £2,000 at 0% with £0) over 1 year give `end_pence == 420000`; a £500 credit card stays flat and subtracts (`end_pence` lower by exactly £500 compared with no card); `rate_shift=0.02` produces a higher end than `0`; `extra_monthly={id: 5000}` adds exactly £600 over 1 year at 0% rate; `stop_contributions_after_years=0.5` over 1 year adds only 6 months of contributions; `inflation=0.03` gives a lower end than `0`; no accounts returns zeros and a months list of the right length; a soft-deleted account is excluded and returns after restore.
- [ ] **Step 2:** Run the tests; expected FAIL.
- [ ] **Step 3: Implement** by summing per-account `project` results month by month (no re-implementation of the growth formula).
- [ ] **Step 4:** Run the tests; expected PASS.
- [ ] **Step 5:** `git add -A && git commit -m "portfolio projection with what-ifs"`.

### Task 3: Targets and milestones

**Files:**
- Create: `finance/targets.py`, `tests/test_targets.py`
- Modify: `finance/api.py`

**Interfaces:**
- Consumes: `portfolio.project_portfolio`, `accounts.net_worth`.
- Produces:
  - `targets.create(conn, name: str, amount_pence: int, target_date: str) -> int`, `targets.list(conn) -> list[dict]`, `targets.delete(conn, target_id) -> None` (soft), `targets.restore(conn, target_id) -> None`.
  - `targets.status(conn, target_id: int, today: str, inflation: float = 0.0) -> dict` returns `{"months_left": int (minimum 1), "projected_pence": int, "gap_pence": int (0 if on track), "on_track": bool, "required_extra_monthly_pence": int, "reachable": bool}`. `projected_pence` is the base portfolio at `months_left`; `required_extra_monthly_pence` is found by bisection of an extra monthly amount added to the largest asset account until the target is met (0 when on track; `reachable` false and value capped at £1,000,000 when no amount in range works).
  - `targets.MILESTONES: list[int]` pence: £1k, £5k, £10k, £25k, £50k, £100k, £250k, £500k, £1m.
  - `targets.milestones(conn, today: str, inflation: float = 0.0) -> list[dict]` returns for each milestone `{"amount_pence", "reached": bool, "months_to_reach": int | None}` using the base projection (None if not reached within 60 years); only the last reached milestone and the next three unreached ones are returned.
- Routes: `GET/POST /api/targets`, `DELETE /api/targets/<id>`, `POST /api/targets/<id>/restore`, `GET /api/targets/<id>/status`, `GET /api/milestones`.

- [ ] **Step 1: Write failing tests:** a target of £10,000 with £6,000 held, 0% growth and £250/month contributions over 16 months is on track (`projected_pence == 1000000`); the same target over 8 months is behind with `gap_pence == 200000` and `required_extra_monthly_pence` such that adding it makes the projection meet the target (assert by re-running `project_portfolio` with that extra); target date in the past gives `months_left == 1`; an already-met target gives `required_extra_monthly_pence == 0`; an impossible target (e.g. £50m in 1 month) returns `reachable False` and finishes quickly; a negative net worth returns `£1k` as the first unreached milestone with no error; no accounts returns milestones unreached with `months_to_reach None`.
- [ ] **Step 2:** Run the tests; expected FAIL.
- [ ] **Step 3: Implement** as specified.
- [ ] **Step 4:** Run the tests; expected PASS.
- [ ] **Step 5:** `git add -A && git commit -m "net worth targets and milestones"`.

### Task 4: Chart periods

**Files:**
- Modify: `finance/accounts.py`, `finance/api.py`, `tests/test_accounts.py`

**Interfaces:**
- Produces: `accounts.period_start(period: str, today: str) -> str | None` for `"1y"` (today minus one year), `"5y"`, `"all"` (None); unknown value raises `ValueError`. `accounts.net_worth_history(conn, since: str | None = None)` and the account snapshot listing accept `since`; routes `GET /api/networth?period=` and `GET /api/accounts/<id>/snapshots?period=` filter accordingly (default `all`). When filtering, the first point is still the carried-forward value at the start so the line begins at the right level.

- [ ] **Step 1: Write failing tests:** `period_start("1y", "2026-12-17") == "2025-12-17"`; `"all"` returns `None`; `"2y"` raises `ValueError`; history for `1y` excludes older points but starts with the carried-forward net worth at the cutoff; empty range returns `[]`; period parameter on the route returns 400 for unknown values.
- [ ] **Step 2:** Run the tests; expected FAIL.
- [ ] **Step 3: Implement** as specified.
- [ ] **Step 4:** Run the tests; expected PASS.
- [ ] **Step 5:** `git add -A && git commit -m "chart periods"`.

### Task 5: Portfolio screen, goals and period buttons

**Files:**
- Modify: `static/app.js`, `static/index.html`, `static/style.css`

**Interfaces:**
- Consumes: `/api/portfolio`, `/api/accounts/<id>/assumptions`, `/api/targets`, `/api/milestones`, `/api/settings`, `/api/networth?period=`.

- [ ] **Step 1: Portfolio screen** (`#/portfolio`, new nav item): history of net worth followed by the projection as a dashed line on one chart; controls for years (slider, default 20), "Show in today's money" toggle with the inflation percentage (saved through settings), what-if controls (rate change in percentage points from -3 to +3, extra per month with an account dropdown, stop contributions after N years), and a summary line "In 20 years: £X (£Y in today's money)". Below the chart, a table of each account's saved rate and monthly contribution, editable inline and saved through the assumptions endpoint, with credit cards marked "held flat". Show "Assumptions, not a forecast". Verify: setting every rate to 0 and contributions to 0 yields a flat line at current net worth.
- [ ] **Step 2: Goals:** a goal card on the Dashboard showing the first target with a progress ring (current net worth vs amount), date, projected value, "On track" or "£X behind: add £Y a month", and the next milestones as a short list with estimated dates; a "Set a goal" form (name, amount using forgiving amount input, date) and a delete with Undo toast. Verify with a target of £100k in 10 years.
- [ ] **Step 3: Periods:** 1Y, 5Y and All buttons above the Dashboard net worth chart and the account history chart; the selection is remembered for the session; empty range shows "No data for this period".
- [ ] **Step 4:** Account detail projection panel gets a "Save as this account's assumptions" button writing to the assumptions endpoint; panel starts from saved assumptions.
- [ ] **Step 5: Verify by hand** in both themes, with an empty database and with real data (including a credit card), then run all tests (expected PASS) and `git add -A && git commit -m "portfolio screen, goals, chart periods"`.

---

## Self-review notes

- Coverage: whole-portfolio projection (T2, T5), what-ifs including extra contributions and stopping contributions (T2, T5), real terms (T1, T2, T5), targets and milestones (T3, T5), chart periods (T4, T5). Retirement drawdown and state pension are deliberately left to Round 3.
- Calls I made: default inflation 2.5%; extra monthly what-if goes to one chosen account; required-extra for a target is added to the largest asset account; credit cards held flat until Round 2.
