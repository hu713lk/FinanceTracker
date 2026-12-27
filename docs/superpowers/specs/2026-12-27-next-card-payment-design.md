# Next card payment: design

**Why:** see at a glance when the next credit card payment is due, so none is missed. Cards are paid by hand,
so a payment stays on screen as overdue until it is marked paid.

**What it does**
- Card terms gain an optional "Payment due day (1 to 31)". In a shorter month a later day means the last day.
- A "Next card payment" card on the Dashboard, straight after net worth: days left, the full date, the card's name
  and the planned monthly payment if one is saved. "Today" and "Tomorrow" are said in words.
- The soonest payment is large, other cards are rows below. It stands out from 7 days before.
- **Paid** moves that card on to the next month. An unpaid date stays, as overdue, until then. Undo is offered.
- Cards without a due day get a link to add one. Without credit cards, nothing is shown.

**Rules**
- Tracking starts the day the due day is first saved, so earlier dates are never overdue.
- Changing the day keeps the months already paid. Clearing it stops tracking.
- Each month is marked separately: with two missed, Paid clears the older one first.

**Not included:** statement or minimum amounts (the app does not know them), weekend and bank holiday
adjustment, notifications outside the app.

**Approaches**
- *Due day on the card's terms, next date worked out (chosen):* set once, repeats by itself.
- *A repeating note in "Coming up":* less code, but not tied to a card and easy to lose in the list.
- *A dated note each month:* works today, but has to be re-entered every month.
