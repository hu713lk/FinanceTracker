# Next Card Payment Implementation Plan

**Goal:** A Dashboard card showing when the next credit card payment is due, with a Paid button.

**Architecture:** Three nullable columns on `debt_terms` (schema 5) hold the due day, the date tracking began and the
last month paid. `finance/card_payments.py` works out the next unpaid date; `static/card-payments.js` draws it.

**Tech stack:** Python standard library, plain JavaScript, unittest.

**Spec:** `docs/superpowers/specs/2026-12-27-next-card-payment-design.md`

## Global constraints
- No new dependencies. Text goes through `h()`, never HTML. Older databases upgrade with rows intact.

## Review focus
- Day 31 in February and in 30-day months: the last day.
- Paying early, across a year end: moves to the following month, not the same one.
- Correcting the due day after paying: the paid month does not come back.
- Double-clicking Paid, or a stale tab: never skips a month.
- Editing the APR: does not lose what has been paid.

### Task 1: Data and rules
Files: `finance/migrate.py`, `finance/debt.py`, `finance/card_payments.py`, `tests/test_card_payments.py`
- [x] Failing tests for the spec's rules and the review focus.
- [x] Schema 5: `due_day INTEGER`, `due_from TEXT`, `paid_month TEXT` (`YYYY-MM`) on `debt_terms`.
- [x] `debt.set_terms(..., due_day=None, today=None)`, keeping `due_from` and `paid_month` on a later save.
- [x] `card_payments.next_due(due_day, due_from, paid_month) -> date`,
      `upcoming(conn, today) -> [{account_id, name, date, days_until, payment_pence}]`,
      `mark_paid(conn, account_id, date)`, `undo_paid(conn, account_id, date)`.

### Task 2: Routes and sample data
Files: `finance/api.py`, `finance/sample.py`
- [x] `due_day` in `PUT /api/accounts/<id>/terms`; `GET /api/card-payments`;
      `POST /api/accounts/<id>/card-paid` and `/card-paid/undo`, body `{date}`.

### Task 3: Screen and docs
Files: `static/card-payments.js`, `static/investments.js`, `static/app.js`, `static/index.html`, `README.md`, `CHANGELOG.md`
- [x] Due day field, Dashboard card, undo toast; checked in a browser in both themes and at phone width.
