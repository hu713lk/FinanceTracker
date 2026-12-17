# Personal Finance Tracker: Design

Date: 2026-12-17. Status: awaiting approval.

## Intent and why
One private place to see everything the user owns and owes: bank account, ISAs, pension, stock plans, gold and other holdings, and credit cards. It shows net worth today and where it could be in future, and lets them plan for goals (holidays, clothes) in "pots". It must be zippable so friends can run it with their own data.

## Goals
- See current balances of every account and a total net worth (assets minus credit card debt).
- ISA and pension accounts get growth projections with adjustable assumptions (interest rate, monthly contribution, years), shown as graphs, with quick low/base/high comparison.
- Support other holdings: stock plans, gold, anything with a value.
- Credit cards as liabilities, subtracted from net worth.
- Pots: named goals with a target amount and date, showing progress and the monthly saving needed.
- Friend-ready: unzip, double-click launcher, own empty database, no personal data in the zip.

## Non-goals (v1)
- Live bank connection (see Approaches / later). Balances are entered by hand or imported from CSV.
- Live price feeds for shares or gold. Values are entered by the user.
- Multi-user logins, hosting, or any cloud sync.
- Moving money, budgeting by transaction, or tax advice.

## Anti-goals
- Any financial data leaving the user's computer.
- Personal data (the user's) ever appearing in the shared zip.
- A setup friends can't complete without technical help.

## Constraints
- UK context: GBP, UK tax year (6 April to 5 April), ISA allowance of £20,000 per tax year.
- Friends need only one thing installed: Python 3.
- The server listens on localhost only.
- No third-party Python packages and no front-end build step, so the folder is the product.

## Approaches considered
- A. Static app, data in browser storage. Easiest to share but data is tied to one browser and easy to lose.
- B. Local Python app with SQLite file. One real database file, easy backup, extensible to bank linking later; needs Python installed. **Chosen by the user.**
- C. Hosted app with logins. Rejected: running a service holding others' financial data.

## Design
**Stack (my call):** Python standard library only (`http.server`, `sqlite3`, `json`), serving a plain HTML/CSS/JavaScript front end. Charts drawn with a small bundled chart library file kept in the folder, so it works offline. `start.bat` (Windows) and `start.command` (Mac) launch the server and open the browser; they show a clear message if Python is missing.

**Data:** one SQLite file `data/finance.db`, created on first run. `data/` is excluded from the zip script.

**Account types:** current/savings, cash ISA, stocks and shares ISA, lifetime ISA, pension, stock plan, other holding (e.g. gold), credit card (liability).

**Balances** are dated snapshots per account, entered by hand or imported from a CSV. Current value is the latest snapshot; history drives the net worth chart.

**Screens**
1. Dashboard: net worth, change since last month, chart over time, breakdown by type, credit card total.
2. Accounts: list grouped by type, add/edit, update balance.
3. Account detail: history graph; for ISA and pension accounts, a projection panel.
4. Projection: sliders for annual growth rate, monthly contribution and years, with an optional inflation adjustment. A "compare" view shows low, base and high lines together. Pension and ISA projections use the same calculator.
5. ISA tracker: contributions against the £20,000 allowance for the current tax year.
6. Pots: name, target amount, target date, saved so far. Shows progress and monthly amount needed. A pot can be earmarked against an account (a label on money already there, not a transfer).
7. Settings: back up database, export CSV, import CSV, reset.

**Money maths:** projection is compound growth with monthly contributions: `balance(n+1) = balance(n) * (1 + r/12) + contribution`. Rates are user assumptions, not forecasts, and the UI says so.

## Calls I made (please check)
- Python stdlib only, and a bundled chart library.
- Gold and stock plans are holdings with a manually entered value.
- Pots are earmarks and goal trackers, not separate accounts.
- Credit cards are shown as negative balances in net worth.
- Currency is GBP only in v1.

## Left to the builder
Visual styling, exact CSV column mapping, file layout inside the folder, test approach.

## Later (not in scope now)
Optional live bank connection for a current account through an Open Banking provider. It needs a provider account and API keys, and would be an add-on rather than part of the shared base.
