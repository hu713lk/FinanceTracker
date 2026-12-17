# Personal Finance Tracker Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A local, zippable web app that tracks bank, ISA, pension, stock plan, other holdings and credit cards, with adjustable growth projections, an ISA allowance tracker and savings pots.

**Architecture:** A Python standard-library HTTP server exposes a small JSON API over a SQLite file and serves a plain HTML/JS front end. Business logic lives in small pure modules (`projection`, `isa`, `pots`, `money`) that the API wraps. Launcher scripts start the server and open the browser.

**Tech Stack:** Python 3.9+ (stdlib only: `http.server`, `sqlite3`, `unittest`, `csv`), vanilla JavaScript, one vendored Chart.js UMD file in `static/vendor/chart.umd.js` (download once with `npm pack chart.js` or from the release, commit it, no runtime network use).

**Spec:** `docs/superpowers/specs/2026-12-17-finance-tracker-design.md`

## Global Constraints

- Python standard library only; no `pip install` for users; no front-end build step.
- Server binds to `127.0.0.1` only, never `0.0.0.0`.
- UK context: GBP only; UK tax year runs 6 April to 5 April; ISA allowance is £20,000 per tax year (the Lifetime ISA counts toward it).
- Money is stored as integer pence everywhere; floats only inside projection maths, rounded to pence on output.
- Database is `data/finance.db`, created on first run; `data/` is never included in the shared zip.
- Dates are ISO `YYYY-MM-DD` in storage and API; the UI shows `DD/MM/YYYY`.
- Account types (exact strings): `current_savings`, `cash_isa`, `stocks_isa`, `lifetime_isa`, `pension`, `stock_plan`, `other_holding`, `credit_card`. Only `credit_card` is a liability (entered as a positive amount owed, subtracted from net worth).
- Projection rates are user assumptions, and the UI says "not a forecast" wherever a projection is shown.
- Tests use `unittest`: run with `python -m unittest discover -s tests -v`.

## Review Focus

- First run with an empty database: dashboard, ISA and pots screens show zeros and friendly empty states, no errors. (Task 2, Task 7)
- Two balance snapshots for the same account on the same date: the later entry replaces the earlier one; "current" is the latest by date, not by insertion order. (Task 2)
- Money typed as `£1,234.5`, `1234`, `1,234.50`, or `abc`: parsed to pence or rejected with a clear message, never a crash. (Task 1)
- Bank CSV with a BOM, quoted fields, DD/MM/YYYY dates and a junk row: good rows import, bad rows are reported by line number. (Task 6)
- Projection with 0% rate, negative rate, 0 years, or 80 years: sensible output, capped at 60 years, no division errors. (Task 3)
- Chosen port already in use: server tries the next ports and prints the URL it actually used. (Task 1)

---

### Task 1: Scaffold, money parsing, database, server skeleton

**Files:**
- Create: `server.py`, `finance/__init__.py`, `finance/money.py`, `finance/db.py`, `finance/api.py`, `static/index.html` (placeholder), `tests/test_money.py`, `tests/test_server.py`, `.gitignore` (ignores `data/`, `dist/`, `__pycache__/`)

**Interfaces:**
- Produces:
  - `money.parse_pence(text: str) -> int` raises `ValueError("Enter an amount like 1234.50")` on bad input; accepts `£`, commas, spaces, up to 2 decimals, negative sign.
  - `money.format_gbp(pence: int) -> str` e.g. `£1,234.50`.
  - `db.connect(path: str) -> sqlite3.Connection` (row factory `sqlite3.Row`, foreign keys on); `db.init(conn) -> None` creates tables: `accounts(id, name, type, provider, created_at)`, `snapshots(id, account_id, date, pence, UNIQUE(account_id, date))`, `contributions(id, account_id, date, pence)`, `pots(id, name, target_pence, target_date, saved_pence, account_id NULL)`.
  - `api.route(method: str, pattern: str)` decorator; patterns like `/api/accounts/<id>`. `api.dispatch(conn, method: str, path: str, query: dict, body: dict) -> tuple[int, dict]` (404 `{"error": ...}` for no match; `ValueError` from handlers becomes 400 `{"error": message}`).
  - `server.make_server(db_path: str, port: int = 8765) -> http.server.ThreadingHTTPServer` tries `port..port+20` and returns the first that binds; `server.main()` prints the URL and serves.

- [ ] **Step 1: Write failing tests** in `tests/test_money.py`: `parse_pence("£1,234.5") == 123450`, `parse_pence("1234") == 123400`, `parse_pence("-5.20") == -520`, `parse_pence("abc")` raises `ValueError`, `format_gbp(123450) == "£1,234.50"`. In `tests/test_server.py`: `GET /api/health` returns `{"ok": true}`; the server's bound address is `127.0.0.1`; occupying the first port makes `make_server` bind a later one.
- [ ] **Step 2:** Run `python -m unittest discover -s tests -v`. Expected: FAIL (modules missing).
- [ ] **Step 3: Implement** the modules above. `server.py` serves `static/` for non-`/api` paths and delegates `/api/*` to `api.dispatch`, reading JSON bodies; DB file at `data/finance.db` (create `data/` if missing).
- [ ] **Step 4:** Run tests. Expected: PASS.
- [ ] **Step 5:** `git init`, then `git add -A && git commit -m "scaffold server, money parsing, schema"`.

### Task 2: Accounts, snapshots, net worth

**Files:**
- Create: `finance/accounts.py`, `tests/test_accounts.py`

**Interfaces:**
- Consumes: `db`, `api.route`, `money.parse_pence`.
- Produces (all take an open `conn`):
  - `create_account(conn, name: str, type: str, provider: str = "") -> int` (rejects unknown `type` with `ValueError`); `list_accounts(conn) -> list[dict]` each including `current_pence` (latest snapshot by date, `0` if none) and `is_liability: bool`.
  - `set_balance(conn, account_id: int, date: str, pence: int) -> None` upserts on `(account_id, date)`.
  - `net_worth(conn) -> dict` `{"assets_pence", "liabilities_pence", "net_pence", "by_type": {type: pence}}`.
  - `net_worth_history(conn) -> list[dict]` one `{"date", "net_pence"}` per distinct snapshot date, carrying forward each account's latest balance up to that date.
- API routes: `GET/POST /api/accounts`, `PUT/DELETE /api/accounts/<id>`, `POST /api/accounts/<id>/snapshots` (body `{date, amount}`, amount parsed with `parse_pence`), `GET /api/accounts/<id>/snapshots`, `GET /api/networth` (returns `net_worth` plus `history`).

- [ ] **Step 1: Write failing tests:** a credit card with £500 owed and a current account with £2,000 gives `net_pence == 150000`; same-date snapshot replaces earlier (`set_balance` 100 then 250 on one date → current 250); a later-dated snapshot entered earlier is still "current"; empty database gives zeros and an empty history; history carries forward balances across accounts; unknown type raises `ValueError`.
- [ ] **Step 2:** Run tests; expected FAIL.
- [ ] **Step 3: Implement** with the signatures above; register routes.
- [ ] **Step 4:** Run tests; expected PASS.
- [ ] **Step 5:** `git add finance tests && git commit -m "accounts, snapshots, net worth"`.

### Task 3: Projection calculator

**Files:**
- Create: `finance/projection.py`, `tests/test_projection.py`

**Interfaces:**
- Produces:
  - `project(balance_pence: int, annual_rate: float, monthly_contribution_pence: int, years: int, inflation: float = 0.0) -> list[dict]` returns one `{"month": int, "balance_pence": int}` per month from 0 to `years*12` (month 0 is the starting balance). Each month: `balance = balance * (1 + annual_rate/12) + contribution`; if `inflation > 0`, report the value deflated by `(1 + inflation) ** (month/12)`. `years` is clamped to `0..60`; rates below `-0.99` raise `ValueError`.
  - `scenarios(balance_pence, annual_rate, monthly_contribution_pence, years, inflation=0.0, spread=0.02) -> dict` with keys `low`, `base`, `high` (rate minus/plus `spread`).
- API route: `GET /api/projection?balance=&rate=&contribution=&years=&inflation=` (balance and contribution as pounds text via `parse_pence`; rate and inflation as percentages, e.g. `5` meaning 5%) returns `{"low": [...], "base": [...], "high": [...]}`.

- [ ] **Step 1: Write failing tests:** `project(100000, 0.0, 10000, 1)[-1]["balance_pence"] == 220000`; `project(1200000, 0.12, 0, 1)[-1]["balance_pence"] == 1352190` (±1 pence); `years=0` returns a single month-0 point; `years=80` is clamped to 60 and returns `len == 60*12 + 1`; negative rate of `-0.05` finishes below the start; with `inflation=0.03` the final value is lower than without.
- [ ] **Step 2:** Run tests; expected FAIL.
- [ ] **Step 3: Implement** as specified, rounding to int pence only on output.
- [ ] **Step 4:** Run tests; expected PASS.
- [ ] **Step 5:** `git add -A && git commit -m "projection calculator"`.

### Task 4: ISA tax year and allowance tracker

**Files:**
- Create: `finance/isa.py`, `tests/test_isa.py`

**Interfaces:**
- Consumes: accounts table, `contributions` table.
- Produces:
  - `tax_year_label(date: str) -> str` e.g. `"2026/27"`; `2026-04-05` → `"2025/26"`, `2026-04-06` → `"2026/27"`.
  - `add_contribution(conn, account_id: int, date: str, pence: int) -> None` (only for `cash_isa`, `stocks_isa`, `lifetime_isa`, otherwise `ValueError`).
  - `isa_summary(conn, tax_year: str) -> dict` `{"tax_year", "allowance_pence": 2000000, "used_pence", "remaining_pence", "over_allowance": bool, "by_account": [{"account_id","name","used_pence"}]}`.
- API routes: `POST /api/accounts/<id>/contributions` (body `{date, amount}`), `GET /api/isa?tax_year=` (default: current tax year from today's date).

- [ ] **Step 1: Write failing tests:** the two boundary dates above; £15,000 across a cash and a stocks ISA gives `remaining_pence == 500000`; a contribution on `2026-04-05` is excluded from `2026/27`; £21,000 total sets `over_allowance` true with `remaining_pence` of 0; contribution to a pension raises `ValueError`; an empty database returns `used_pence == 0`.
- [ ] **Step 2:** Run tests; expected FAIL.
- [ ] **Step 3: Implement** with signatures above.
- [ ] **Step 4:** Run tests; expected PASS.
- [ ] **Step 5:** `git add -A && git commit -m "ISA tracker"`.

### Task 5: Pots

**Files:**
- Create: `finance/pots.py`, `tests/test_pots.py`

**Interfaces:**
- Produces:
  - `create_pot(conn, name: str, target_pence: int, target_date: str, account_id: int | None = None) -> int`; `list_pots(conn, today: str) -> list[dict]` each with `saved_pence`, `target_pence`, `percent` (0-100, capped), `monthly_needed_pence`; `add_to_pot(conn, pot_id: int, pence: int) -> None` (may be negative to withdraw, never below 0); update and delete helpers.
  - `monthly_needed(target_pence, saved_pence, today: str, target_date: str) -> int`: remaining divided by whole months left rounded up to pence, minimum 1 month; `0` when saved ≥ target.
- API routes: `GET/POST /api/pots`, `PUT/DELETE /api/pots/<id>`, `POST /api/pots/<id>/add` (body `{amount}`).

- [ ] **Step 1: Write failing tests:** target £1,200, saved 0, today `2026-12-17`, date `2027-12-17` → `10000`; date in the past → full remaining; saved above target → `0`; withdrawing more than saved leaves `0`; percent is capped at 100; empty database lists no pots.
- [ ] **Step 2:** Run tests; expected FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4:** Run tests; expected PASS.
- [ ] **Step 5:** `git add -A && git commit -m "savings pots"`.

### Task 6: CSV import/export and backup

**Files:**
- Create: `finance/csvio.py`, `tests/test_csvio.py`

**Interfaces:**
- Produces:
  - `import_balances(conn, account_id: int, csv_text: str) -> dict` returns `{"imported": int, "errors": [{"line": int, "message": str}]}`. Header detection is case-insensitive: needs a column named `date` and one named `balance` (or `amount`). Accepts a BOM, quoted fields, and `DD/MM/YYYY` or `YYYY-MM-DD` dates; amounts through `parse_pence`; bad rows are skipped and reported, good rows still import.
  - `export_csv(conn) -> str` with columns `account,type,date,balance`.
  - `backup_bytes(db_path: str) -> bytes` a consistent copy of the database (use `sqlite3` backup API, not a raw file copy).
- API routes: `POST /api/accounts/<id>/import` (body `{csv}`), `GET /api/export.csv`, `GET /api/backup` (download `finance-backup.db`), `POST /api/reset` (body `{confirm: "RESET"}` wipes all tables, otherwise 400).

- [ ] **Step 1: Write failing tests:** a CSV starting with a BOM and containing `date,balance` rows in DD/MM/YYYY imports all rows; a row with `abc` as balance is reported with its line number while others import; missing balance column returns an error and imports 0; export then re-import round-trips; reset without the confirm word returns 400.
- [ ] **Step 2:** Run tests; expected FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4:** Run tests; expected PASS.
- [ ] **Step 5:** `git add -A && git commit -m "csv import, export, backup"`.

### Task 7: Front end shell, dashboard and accounts

**Files:**
- Create: `static/index.html`, `static/app.js`, `static/style.css`, `static/vendor/chart.umd.js`
- Modify: `tests/test_server.py` (static-serving test)

**Interfaces:**
- Consumes: `/api/networth`, `/api/accounts`, `/api/accounts/<id>/snapshots`.
- Produces: single-page app with hash routes `#/`, `#/accounts`, `#/accounts/<id>`, `#/isa`, `#/pots`, `#/settings`; a `api(method, path, body)` helper in `app.js` returning parsed JSON or throwing with the server's `error` text; a `fmtGBP(pence)` helper; a top nav; a shared inline error banner.

- [ ] **Step 1: Write failing test:** `GET /` returns 200 with `text/html`, and `GET /static/vendor/chart.umd.js` returns 200.
- [ ] **Step 2:** Run tests; expected FAIL.
- [ ] **Step 3: Implement** the shell and two screens. Dashboard: net worth card, assets and credit card totals, line chart of `history`, breakdown by type. Empty state: "Add your first account" link, zeros, no chart error. Accounts: list grouped by type with current balance, add-account form (name, type dropdown, provider), "Update balance" inline form (date defaults to today, amount text).
- [ ] **Step 4:** Run tests, then start the server and check by hand: add a current account and a credit card, enter balances, dashboard net worth equals current minus card, empty first-run state looks right.
- [ ] **Step 5:** `git add -A && git commit -m "front end shell, dashboard, accounts"`.

### Task 8: Account detail with projection, ISA tracker, pots, settings screens

**Files:**
- Modify: `static/app.js`, `static/index.html`, `static/style.css`

**Interfaces:**
- Consumes: `/api/projection`, `/api/isa`, `/api/accounts/<id>/contributions`, `/api/pots...`, `/api/accounts/<id>/import`, `/api/backup`, `/api/export.csv`, `/api/reset`.

- [ ] **Step 1: Account detail** (`#/accounts/<id>`): balance history chart; for `cash_isa`, `stocks_isa`, `lifetime_isa`, `pension`, `stock_plan` and `other_holding`, a projection panel with starting balance (defaults to current), annual rate, monthly contribution, years (default 10), inflation toggle and rate; low/base/high chart plus final values; sliders and number inputs update the chart live; text "Assumptions, not a forecast". Verify: setting rate 0 and £100/month for 1 year on £1,000 shows £2,200.
- [ ] **Step 2: ISA tracker** (`#/isa`): tax-year label, progress bar of used vs £20,000, remaining amount, per-account list, "Add contribution" form; over-allowance shows a clear warning. Verify with £21,000 of contributions.
- [ ] **Step 3: Pots** (`#/pots`): create (name, target, date, optional account), progress bar, monthly needed, add/withdraw, delete with confirm. Verify the £1,200 over 12 months case shows £100.00 per month.
- [ ] **Step 4: Settings** (`#/settings`): Back up, Export CSV, Import CSV for a chosen account (file picker, shows imported count and per-line errors), Reset (requires typing RESET).
- [ ] **Step 5:** Run all tests and the manual checks above; `git add -A && git commit -m "projection, ISA, pots, settings screens"`.

### Task 9: Launchers, packaging and docs

**Files:**
- Create: `start.bat`, `start.command`, `make_zip.py`, `README.md`, `tests/test_packaging.py`

**Interfaces:**
- Produces: `make_zip.build(src_dir: str, out_path: str) -> list[str]` returns the archived file names; excludes `data/`, `dist/`, `.git/`, `__pycache__/`, `docs/`.

- [ ] **Step 1: Write failing tests:** after creating a fake `data/finance.db` in a temp copy, the built zip contains `server.py`, `static/index.html`, `start.bat`, `start.command` and does not contain anything under `data/`.
- [ ] **Step 2:** Run tests; expected FAIL.
- [ ] **Step 3: Implement** `make_zip.py`; `start.bat` and `start.command` run `python server.py` (or `python3` on Mac, with `chmod +x`), open the printed URL in the default browser, and print "Python 3 is required: https://www.python.org/downloads/" if it is missing. `README.md`: friend-facing quick start (install Python, double-click launcher, where data lives, how to back up) and developer notes.
- [ ] **Step 4:** Run all tests (expected PASS). Build the zip, unzip it in a fresh folder, start it, and confirm an empty first-run app with no personal data.
- [ ] **Step 5:** `git add -A && git commit -m "launchers, packaging, readme"`.

---

## Self-review notes

- Spec coverage: balances and net worth (T2, T7), ISA and pension projections with adjustable assumptions and low/base/high (T3, T8), other holdings and stock plans (T2 types, T8), credit cards as liabilities (T2), pots (T5, T8), ISA allowance tracker (T4, T8), CSV, backup and reset (T6, T8), friend-ready zip (T9). Live bank connection is intentionally out of scope.
- One addition to the spec: a `contributions` table, needed to measure ISA allowance use separately from balances.
