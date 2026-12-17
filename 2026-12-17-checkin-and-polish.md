# Monthly Check-in and Polish Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make entering and updating money fast (a one-page monthly check-in, guided account creation, forgiving amount boxes, undo) and give the app a more polished look.

**Architecture:** Small additions to the existing Python API (a batch check-in endpoint, optional opening balance, soft delete with restore, a settings table, per-type default rates) plus a front-end restyle with design tokens, account-type icons and progress rings. Existing behaviour, tests and data must keep working.

**Tech Stack:** Unchanged: Python stdlib, SQLite, vanilla JS, vendored Chart.js. No frameworks, no CDN, works offline.

**Spec:** `docs/superpowers/specs/2026-12-17-finance-tracker-design.md` (this plan extends it). **Before starting, read the existing code** (`finance/`, `server.py`, `static/app.js`, `tests/`) and follow its conventions; names below that already exist (e.g. `parse_pence`, `api.route`) are used as-is.

## Global Constraints

- Python standard library only; no new runtime dependencies, no front-end build step, no network at runtime.
- Money stays as integer pence. Credit cards are still entered as a positive amount owed.
- All existing tests must keep passing: `python -m unittest discover -s tests -v`.
- Existing databases (yours and friends') must upgrade in place with no data loss; never require deleting `finance.db`.
- Colour is never the only way to tell account types apart (always an icon or label too); text contrast at least 4.5:1.
- Theme setting must persist in the packaged desktop app, so it is stored server-side, not in browser storage.

## Review Focus

- Opening an existing database created before this change: all accounts, snapshots, pots and contributions survive the schema upgrade; running the upgrade twice is harmless. (Task 1)
- Check-in with a blank row, an invalid amount (`abc`), and a valid row together: nothing is saved, the response names the bad account, and the blank row is simply skipped when everything else is valid. (Task 2)
- Check-in for an account that has never had a balance: box starts empty, no crash, not counted as zero. (Task 2, Task 5)
- Amount edge cases: `1.2k`, `2m`, `£1,200`, `-1k`, `1.2.3k`, `k`, empty: parsed or cleanly rejected. (Task 3)
- Undo after deleting an account or pot, including after the app is closed and reopened within 30 days; permanent purge after 30 days. (Task 1)
- 30+ accounts on the check-in page: still usable with keyboard only, and the live total stays visible. (Task 5)

---

### Task 1: Schema upgrade, settings, soft delete

**Files:**
- Create: `finance/migrate.py`, `tests/test_migrate.py`
- Modify: `finance/db.py` (call migrations from `init`), accounts and pots modules (soft delete, restore), `finance/api.py` routes

**Interfaces:**
- Produces:
  - `migrate.upgrade(conn) -> None` uses `PRAGMA user_version`; idempotent. Version 1 adds `deleted_at TEXT NULL` to `accounts` and `pots`, and creates `settings(key TEXT PRIMARY KEY, value TEXT)`.
  - `migrate.purge_deleted(conn, today: str, days: int = 30) -> int` permanently removes rows (and their snapshots/contributions) soft-deleted more than `days` ago; returns the number purged. Call it at server start.
  - Soft delete: existing `DELETE /api/accounts/<id>` and `DELETE /api/pots/<id>` now set `deleted_at`; listings, net worth, ISA summary and pots listing ignore deleted rows. New `POST /api/accounts/<id>/restore` and `POST /api/pots/<id>/restore`.
  - `GET /api/settings` returns `{"theme": "dark"}` by default; `PUT /api/settings` body `{"theme": "dark"|"light"}` (400 otherwise).

- [ ] **Step 1: Write failing tests:** a database built with the old schema and sample rows upgrades with all rows intact and `user_version == 1`; `upgrade` run twice changes nothing; deleting an account removes it from `list_accounts` and from `net_worth`, restoring brings it back with its balances; `purge_deleted` with a row deleted 31 days ago removes it and one deleted 5 days ago keeps it; `PUT /api/settings` with `{"theme": "pink"}` returns 400; settings persist across a new connection.
- [ ] **Step 2:** Run the tests; expected FAIL.
- [ ] **Step 3: Implement** as specified. Run `purge_deleted` once from `server.py` startup.
- [ ] **Step 4:** Run the tests; expected PASS. Start the app against your real existing database and confirm everything is still there.
- [ ] **Step 5:** `git add -A && git commit -m "schema upgrade, soft delete with restore, settings"`.

### Task 2: Check-in API

**Files:**
- Create: `finance/checkin.py`, `tests/test_checkin.py`

**Interfaces:**
- Consumes: `accounts.set_balance(conn, account_id, date, pence)`, `money.parse_pence`.
- Produces:
  - `checkin.rows(conn, today: str) -> list[dict]` one per active account: `{"account_id", "name", "type", "provider", "is_liability", "last_pence": int | None, "last_date": str | None}`, ordered by type group then name.
  - `checkin.save(conn, date: str, balances: dict[int, str]) -> dict` for each non-blank entry parses with `parse_pence`; if any entry is invalid raises `CheckinError(errors: dict[int, str])` and saves nothing; otherwise upserts every valid row in one transaction and returns `{"saved": int, "net_pence": int, "change_pence": int | None}` (`change_pence` is net worth now minus net worth before, `None` when no prior balances).
  - `checkin.days_since_update(conn, today: str) -> int | None` days since the newest snapshot of any account, `None` if there are no snapshots.
- API: `GET /api/checkin` returns `{"rows": [...], "days_since_update": int | null}`; `POST /api/checkin` body `{"date", "balances": {"<id>": "1,200.50"}}` returns the save result, or 400 `{"error": "...", "fields": {"<id>": "message"}}`.

- [ ] **Step 1: Write failing tests:** rows for an account with no snapshots has `last_pence None`; `save` with `{1: "1,000", 2: ""}` saves one row and skips the blank; `save` with one good and one `"abc"` raises `CheckinError` naming that account id and leaves the good one unsaved; saving the same date twice replaces rather than duplicates; credit card £500 reduces `net_pence`; `change_pence` equals the difference; `days_since_update` is `None` on an empty database.
- [ ] **Step 2:** Run the tests; expected FAIL.
- [ ] **Step 3: Implement** as specified, wrapping `save` in a single SQLite transaction.
- [ ] **Step 4:** Run the tests; expected PASS.
- [ ] **Step 5:** `git add -A && git commit -m "monthly check-in API"`.

### Task 3: Forgiving amounts, opening balances, defaults

**Files:**
- Create: `finance/defaults.py`, `tests/test_defaults.py`
- Modify: `finance/money.py` (extend `parse_pence`), accounts creation route, `tests/test_money.py`

**Interfaces:**
- Produces:
  - `parse_pence` additionally accepts a trailing `k` (thousands) or `m` (millions), case-insensitive: `"1.2k" → 120000`, `"2m" → 200000000`, `"-1k" → -100000`; still rejects `"1.2.3k"`, `"k"`, `""` with the existing `ValueError`.
  - `defaults.DEFAULT_RATES: dict[str, float]` my illustrative assumptions, not forecasts: `current_savings 0.03`, `cash_isa 0.04`, `stocks_isa 0.05`, `lifetime_isa 0.05`, `pension 0.05`, `stock_plan 0.05`, `other_holding 0.02`, `credit_card 0.0`. `defaults.POT_PRESETS: list[str]` = `["Holiday", "Emergency fund", "Clothes", "Car", "Home"]`.
  - `GET /api/accounts` entries gain `default_rate`; `GET /api/presets` returns `{"pots": [...]}`; `POST /api/accounts` accepts optional `opening_balance` (amount text) and `date` (default today) and records a snapshot in the same transaction; invalid opening balance → 400 and no account created.

- [ ] **Step 1: Write failing tests:** the amount cases above; every account type has a default rate; creating an account with `opening_balance "2.5k"` gives `current_pence == 250000`; creating one with `opening_balance "abc"` returns 400 and creates no account.
- [ ] **Step 2:** Run the tests; expected FAIL.
- [ ] **Step 3: Implement** as specified. Make the projection panel (front end, Task 5) use `default_rate` as its starting rate.
- [ ] **Step 4:** Run the tests; expected PASS.
- [ ] **Step 5:** `git add -A && git commit -m "forgiving amounts, opening balance, defaults"`.

### Task 4: Design system and restyle

**Files:**
- Modify: `static/style.css`, `static/index.html`, `static/app.js`
- Create: `static/icons.js` (inline SVG per account type), `static/provider-list.js` (array of common UK providers for autocomplete: Monzo, Starling, Barclays, Lloyds, HSBC, NatWest, Santander, Halifax, Nationwide, Vanguard, Hargreaves Lansdown, AJ Bell, Trading 212, Freetrade, InvestEngine, Nest, Aviva, Scottish Widows, Legal & General, Moneybox, Chip, Coinbase, plus an empty free-text fallback)

**Interfaces:**
- Produces: CSS custom properties for colour, spacing and radius in `:root` and `[data-theme="light"]`; per-type accent colours; `icon(type: string) -> string` (SVG markup); `ring(percent: number, label: string) -> string` (SVG progress ring); theme loaded from `GET /api/settings` at start and switched with a toggle that calls `PUT /api/settings`.

- [ ] **Step 1:** Define the tokens and a dark and light theme; larger net-worth figures, card layouts with consistent padding, calmer chart colours matching the tokens (update Chart.js datasets and gridlines to read from the CSS variables).
- [ ] **Step 2:** Show each account with its type icon and accent colour on the Accounts and Dashboard screens; use `ring()` for the ISA allowance and for pots, with the percentage as text beside it.
- [ ] **Step 3:** Add the theme toggle in the nav and persist it through `/api/settings`.
- [ ] **Step 4: Verify by hand** in both themes: all screens readable, no text below contrast, rings and icons render, chart colours follow the theme; close and reopen the desktop app and confirm the theme persisted.
- [ ] **Step 5:** `git add -A && git commit -m "design system, icons, rings, theme toggle"`.

### Task 5: Check-in screen, guided add, undo

**Files:**
- Modify: `static/app.js`, `static/index.html`, `static/style.css`

**Interfaces:**
- Consumes: `GET/POST /api/checkin`, `POST /api/accounts` with `opening_balance`, `/api/presets`, restore endpoints, `icon()`, `ring()`, `provider-list.js`.

- [ ] **Step 1: Check-in screen** (`#/checkin`, first item in the nav and a primary button on the Dashboard): date field (defaults to today); one row per account with icon, name, last balance and date, and one amount box prefilled with the last balance (empty if none); Enter moves to the next row; each row shows the change since last time (e.g. `+£120.00`) as you type; a pinned footer shows the live net worth and change, and a Save all button. Saving shows a success message with the net-worth change and returns to the Dashboard; a 400 highlights the named rows with their messages and saves nothing.
- [ ] **Step 2: Reminder banner** on the Dashboard when `days_since_update` is above 28 or null while accounts exist: "It's been N days. Start your check-in".
- [ ] **Step 3: Guided Add account** replaces the old form: large tiles for each account type with icon, then name, provider (autocomplete from `provider-list.js`), and opening balance in one step; an inline "Add another" after saving.
- [ ] **Step 4: Pots:** the create form offers the presets as one-tap chips filling the name; projection panel starts from the account's `default_rate`.
- [ ] **Step 5: Undo:** replace delete confirmations for accounts and pots with a toast "Deleted X. Undo" lasting 8 seconds that calls the restore endpoint.
- [ ] **Step 6: Verify by hand:** add five accounts via the guided flow, run a check-in with keyboard only (Tab and Enter), try one bad amount and see the row highlighted, delete and undo an account, run the check-in with 30 accounts and confirm the footer stays visible. Run all tests; expected PASS.
- [ ] **Step 7:** `git add -A && git commit -m "check-in screen, guided add, undo, presets"`.

---

## Self-review notes

- Coverage: monthly check-in (T2, T5), easier entry (T3, T5), undo (T1, T5), look (T4), reminders (T5). Not included: live bank connection, bank CSV mapping UI.
- Defaults in `DEFAULT_RATES` are illustrative assumptions for starting the sliders, not forecasts; the UI keeps the "not a forecast" wording.
- Because I haven't seen the generated code, Claude Code should reconcile names and file layout with what exists before editing.
