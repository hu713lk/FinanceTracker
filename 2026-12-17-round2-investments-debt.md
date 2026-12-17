# Round 2: Investments, Debt and Property Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let investment accounts hold individual holdings (funds, shares, gold) with units, price and cost so gains and losses show; model credit cards, loans and mortgages with payoff projections; add property with equity; and feed all of it into the portfolio projection.

**Architecture:** New tables and pure modules (`holdings`, `debt`) sit beside the existing ones. An account with holdings gets its balance from them: recording prices writes a normal account snapshot, so net worth history, the check-in and projections keep working unchanged. Debts with saved terms follow a payoff schedule in the portfolio projection instead of staying flat.

**Tech Stack:** Unchanged (Python stdlib, SQLite, vanilla JS, vendored Chart.js).

**Spec:** `docs/superpowers/specs/2026-12-17-finance-tracker-design.md`, extended by the check-in plan and the Round 1 plan. **Prerequisite:** both earlier plans are done (migration version 2, `settings`, `assumptions`, `portfolio.project_portfolio`, `checkin`). **Read the existing code first** and follow its conventions.

## Global Constraints

- Python standard library only; no new runtime dependencies; works offline.
- Money is integer pence. The one exception: a holding's unit price is stored as a real number of pence (`price_pence REAL`) because prices like £0.0123 or £65.43 per gram need it; every value shown or summed is rounded to whole pence, and an account total is the sum of its holdings' rounded values.
- New account types (exact strings): `loan`, `mortgage` (both liabilities, entered as positive amount owed), `property` (asset). Liabilities are now `credit_card`, `loan`, `mortgage`; update every place that treats only `credit_card` as a liability.
- Interest uses a monthly rate of `apr / 12`; this is an approximation of a UK APR and the UI says "estimate".
- Payoff schedules stop at 600 months; a payment that does not exceed the monthly interest means "never paid off" (not an error).
- Existing databases upgrade in place (migration version 3); all existing tests keep passing: `python -m unittest discover -s tests -v`.
- Debts without saved terms keep the Round 1 behaviour (held flat).

## Review Focus

- Debt payment at or below the monthly interest, zero balance, 0% APR, and a 40-year mortgage (480 months): all return sensible results; "never paid off" is a normal result, not a crash. (Task 2)
- Selling more units than held is rejected; selling all units leaves 0 units and 0 cost; a tiny fractional unit (`0.0001`) and a price of `0` or negative are handled. (Task 3)
- An account that already has manual balance history and then gains holdings: history stays, and the next price recording writes a new snapshot equal to the holdings' total. (Task 3)
- Check-in for an account with holdings does not also accept a manual balance for that account: clear 400 naming it. (Task 4)
- Upgrading a version-2 database with real data to version 3 loses nothing. (Task 1)
- Portfolio with a mortgage and a credit card without terms: mortgage amortises, card stays flat, net worth never miscounts a liability as an asset. (Task 2)
- Property linked to a mortgage that is later deleted (soft) or restored: equity updates and never crashes. (Task 1)

---

### Task 1: New types, debt terms, property equity, migration

**Files:**
- Create: `finance/debt.py` (terms only for now), `tests/test_debt_terms.py`
- Modify: `finance/migrate.py` (version 3), `finance/accounts.py` (types, liability set, equity), `finance/defaults.py`, `finance/api.py`

**Interfaces:**
- Produces:
  - Migration version 3 creates `debt_terms(account_id INTEGER PRIMARY KEY REFERENCES accounts(id), apr REAL NOT NULL, monthly_payment_pence INTEGER NOT NULL, credit_limit_pence INTEGER NULL, term_months INTEGER NULL)`; `holdings(id INTEGER PRIMARY KEY, account_id INTEGER NOT NULL REFERENCES accounts(id), name TEXT NOT NULL, kind TEXT NOT NULL, unit_label TEXT NOT NULL DEFAULT 'units', units REAL NOT NULL, cost_pence INTEGER NOT NULL DEFAULT 0, deleted_at TEXT NULL)`; `holding_prices(holding_id INTEGER NOT NULL REFERENCES holdings(id), date TEXT NOT NULL, price_pence REAL NOT NULL, PRIMARY KEY (holding_id, date))`; `property_links(property_id INTEGER PRIMARY KEY REFERENCES accounts(id), mortgage_id INTEGER NOT NULL REFERENCES accounts(id))`; idempotent.
  - `accounts.LIABILITY_TYPES = {"credit_card", "loan", "mortgage"}`; `list_accounts` marks `is_liability` from it; `net_worth` and history subtract all of them; `defaults.DEFAULT_RATES` gains `property 0.03`, `loan 0.0`, `mortgage 0.0`.
  - `debt.get_terms(conn, account_id: int) -> dict | None`; `debt.set_terms(conn, account_id: int, apr: float, monthly_payment_pence: int, credit_limit_pence: int | None = None, term_months: int | None = None) -> None` (only for liability accounts, `apr` in `0..1.0`, payment ≥ 0, else `ValueError`); `debt.utilisation(conn, account_id: int) -> float | None` (balance / limit, `None` without a limit).
  - `accounts.equity(conn, property_id: int) -> dict | None` returns `{"value_pence", "mortgage_pence", "equity_pence"}` or `None` if the property has no live linked mortgage; `accounts.link_mortgage(conn, property_id: int, mortgage_id: int) -> None`.
  - Routes: `GET/PUT /api/accounts/<id>/terms` (PUT body `{"apr": 22.9, "monthly_payment": "150", "credit_limit": "3000", "term_months": null}`, `apr` as percent), `PUT /api/accounts/<id>/link-mortgage` (body `{"mortgage_id": 7}`), account listings include `terms`, `utilisation` and `equity` where relevant.

- [ ] **Step 1: Write failing tests:** a version-2 database upgrades to 3 with rows intact, twice harmlessly; a £200,000 mortgage and £150,000 property give `equity_pence == 5000000` and net worth counts the mortgage as a liability; `create_account` accepts `loan`, `mortgage`, `property`; `set_terms` on a current account raises `ValueError`; `utilisation` is `0.5` for £1,500 owed on a £3,000 limit and `None` with no limit; equity is `None` after the mortgage is soft-deleted and returns after restore.
- [ ] **Step 2:** Run the tests; expected FAIL.
- [ ] **Step 3: Implement** as specified.
- [ ] **Step 4:** Run the tests; expected PASS. Start the app on your real database and confirm nothing was lost.
- [ ] **Step 5:** `git add -A && git commit -m "debt terms, loan/mortgage/property types, equity"`.

### Task 2: Payoff engine and portfolio integration

**Files:**
- Modify: `finance/debt.py`, `finance/portfolio.py`, `finance/api.py`
- Create: `tests/test_payoff.py`

**Interfaces:**
- Produces:
  - `debt.payoff(balance_pence: int, apr: float, monthly_payment_pence: int, extra_monthly_pence: int = 0) -> dict` returns `{"months": int | None, "total_interest_pence": int, "series": [{"month": int, "balance_pence": int}]}`. Each month: add `balance * apr / 12`, subtract the payment (plus extra), never below zero; the last payment is whatever remains. `months` is `None` when the payment does not exceed the first month's interest or 600 months pass; the series then runs to 600 months.
  - `portfolio.project_portfolio` (existing signature) now projects each liability that has saved terms with `debt.payoff`, where `extra_monthly[account_id]` for a liability is an extra payment; liabilities without terms stay flat.
  - Route: `GET /api/accounts/<id>/payoff?extra=` returns the payoff result plus `balance_pence` and `terms`.

- [ ] **Step 1: Write failing tests:** £1,200 at 0% with £100/month gives `months == 12` and `total_interest_pence == 0`; £1,000 at 12% APR with £100/month gives `months == 11` and `total_interest_pence` between 5800 and 6000; the same with `extra_monthly_pence=100` finishes in fewer months with less interest; payment of £5/month on £1,000 at 24% gives `months is None` without hanging; balance 0 gives `months == 0` and an empty or single-point series; a 480-month mortgage-style schedule completes; portfolio with a £500 card having terms (£100/month, 0%) ends £500 better after 5 months than the same card held flat; a card without terms stays flat.
- [ ] **Step 2:** Run the tests; expected FAIL.
- [ ] **Step 3: Implement** `payoff` as a month loop; change `project_portfolio` to use it for liabilities with terms.
- [ ] **Step 4:** Run the tests; expected PASS (including the Round 1 portfolio tests).
- [ ] **Step 5:** `git add -A && git commit -m "debt payoff engine and portfolio integration"`.

### Task 3: Holdings and gains

**Files:**
- Create: `finance/holdings.py`, `tests/test_holdings.py`
- Modify: `finance/accounts.py` (balance from holdings), `finance/api.py`

**Interfaces:**
- Produces (all take `conn`):
  - `holdings.create(conn, account_id: int, name: str, kind: str, units: float, cost_pence: int, unit_label: str = "units") -> int` (`kind` one of `fund`, `share`, `gold`, `cash`, `other`; allowed only on `stocks_isa`, `lifetime_isa`, `cash_isa`, `pension`, `stock_plan`, `other_holding`, otherwise `ValueError`; `units` > 0).
  - `holdings.set_price(conn, holding_id: int, date: str, price_pence: float) -> None` (price ≥ 0, upsert on `(holding_id, date)`).
  - `holdings.add_purchase(conn, holding_id: int, units: float, cost_pence: int) -> None` increases both; `holdings.sell(conn, holding_id: int, units: float) -> None` reduces units and reduces cost in proportion (average cost); selling more than held raises `ValueError`.
  - `holdings.list_for_account(conn, account_id: int) -> list[dict]` each `{"id","name","kind","unit_label","units","price_pence","value_pence","cost_pence","gain_pence","gain_percent"}` using the latest price (0 if none) and rounding `value_pence` to whole pence.
  - `holdings.record_prices(conn, date: str, prices: dict[int, str]) -> dict` parses each price as pounds per unit (via `parse_pence` rules extended to decimals, e.g. `"65.432"`), saves them, then for every affected account writes an account snapshot for `date` equal to the sum of its holdings' rounded values; returns `{"updated_accounts": [ids]}`. Invalid price raises `ValueError` naming the holding and saves nothing.
  - `holdings.summary(conn) -> dict` `{"value_pence","cost_pence","gain_pence"}` across all accounts with holdings.
- Routes: `GET/POST /api/accounts/<id>/holdings`, `PUT/DELETE /api/holdings/<id>` (soft delete, `POST /api/holdings/<id>/restore`), `POST /api/holdings/<id>/purchase`, `POST /api/holdings/<id>/sell`, `POST /api/holdings/prices` (body `{"date","prices":{"<id>":"65.43"}}`), `GET /api/holdings/summary`.

- [ ] **Step 1: Write failing tests:** 10 units bought for £500 now priced £60 gives value £600, gain £100, gain percent 20; selling 5 units leaves 5 units and cost £250; selling 11 raises `ValueError`; selling all leaves 0 units and 0 cost; `add_purchase` of 2 units for £130 updates units and cost; fractional `0.0001` units are accepted; price `-1` and `"abc"` are rejected and nothing is saved; `record_prices` writes a snapshot equal to the sum of rounded holding values and an earlier manual snapshot remains in history; holdings on a current account raise `ValueError`; a holding without a price counts as £0 value, not an error.
- [ ] **Step 2:** Run the tests; expected FAIL.
- [ ] **Step 3: Implement** as specified; extend amount parsing for unit prices in `money.py` without changing `parse_pence`'s existing behaviour (new function `parse_unit_price(text: str) -> float` returning pence per unit).
- [ ] **Step 4:** Run the tests; expected PASS.
- [ ] **Step 5:** `git add -A && git commit -m "holdings with units, prices, cost and gains"`.

### Task 4: Check-in with holdings

**Files:**
- Modify: `finance/checkin.py`, `tests/test_checkin.py`

**Interfaces:**
- Produces: `checkin.rows` entries gain `"holdings": list[dict]` (same shape as `holdings.list_for_account`, empty when none) and `"has_holdings": bool`. `checkin.save(conn, date: str, balances: dict[int, str], prices: dict[int, str] | None = None) -> dict` also records holding prices through `holdings.record_prices` in the same transaction; a manual balance for an account that has holdings raises `CheckinError` naming that account (message: "Update the prices instead"); response gains `gain_pence` (total gain across holdings after saving). `POST /api/checkin` accepts `prices`.

- [ ] **Step 1: Write failing tests:** rows for an account with two holdings include both with last prices; saving prices and a balance for a different account in one call succeeds and net worth reflects both; a manual balance for the holdings account raises `CheckinError` and saves nothing at all; one invalid price fails the whole save.
- [ ] **Step 2:** Run the tests; expected FAIL.
- [ ] **Step 3: Implement** as specified.
- [ ] **Step 4:** Run the tests; expected PASS.
- [ ] **Step 5:** `git add -A && git commit -m "check-in supports holding prices"`.

### Task 5: Front end for holdings, debt and property

**Files:**
- Modify: `static/app.js`, `static/icons.js`, `static/style.css`, `static/index.html`

**Interfaces:**
- Consumes: holdings, terms, payoff, equity and check-in endpoints above.

- [ ] **Step 1: Guided add** gains tiles for Loan, Mortgage and Property (with icons); Loan and Mortgage ask for APR, monthly payment and optional term; Credit card asks for APR, monthly payment and credit limit (all optional except the account name); Property can pick a mortgage to link.
- [ ] **Step 2: Account detail for investment accounts:** a Holdings table (name, units, price, value, cost, gain with green or red and an up/down arrow so colour is not the only cue), an "Add holding" form (name, kind chips Fund/Share/Gold/Cash, units, unit label, amount paid), Buy more and Sell actions, soft delete with Undo toast; header shows total value, cost and gain. Verify with 10 units of gold at £500 cost priced £60: gain £100 and 20%.
- [ ] **Step 3: Account detail for debts:** terms form; payoff panel with a balance-over-time chart, "debt-free in N months (date)" or "payment too low to ever clear this", total interest (labelled "estimate"), and an overpayment slider using `/payoff?extra=`; credit cards show a utilisation bar when a limit is set. Verify with £1,000 at 12% and £100/month: 11 months.
- [ ] **Step 4: Property and Dashboard:** property cards show value, linked mortgage and equity; Dashboard gains an Investments card with total value, cost and gain; the Portfolio screen's assumptions table shows debt payments and no longer says "held flat" for debts with terms.
- [ ] **Step 5: Check-in screen:** accounts with holdings expand to one price box per holding (prefilled with the last price) and a live account total; the other rows are unchanged. Verify keyboard-only entry with two investment accounts and a manual current account.
- [ ] **Step 6:** Check all screens in both themes and with an empty database, run all tests (expected PASS), then `git add -A && git commit -m "front end for holdings, debt and property"`.

---

## Self-review notes

- Coverage: holdings with units and gains including gold (T3, T5), debt tracking with limits, APR, loans, mortgage and payoff (T1, T2, T5), property and equity (T1, T5), portfolio integration (T2), check-in (T4). Not included: investment contributions over time as a ledger, share price feeds, mortgage fixed-rate end dates (Round 3).
- Calls I made: holdings live inside investment-type accounts and drive that account's balance; unit prices are the one real-number exception to integer pence; interest uses `apr/12`; average-cost method for sales; equity is shown by linking a property to one mortgage.
