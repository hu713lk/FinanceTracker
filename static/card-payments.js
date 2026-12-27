"use strict";

/* The next credit card payment. Uses the helpers in app.js, which loads after this file. */

const DUE_SOON_DAYS = 7;

function dueWords(days) {
  if (days === 0) return "Today";
  if (days === 1) return "Tomorrow";
  const count = Math.abs(days);
  return `${count} ${count === 1 ? "day" : "days"}${days < 0 ? " overdue" : ""}`;
}

/** 2027-01-14 as "Thursday 14 January 2027". */
function longDate(iso) {
  const part = (options) => new Date(`${iso}T00:00:00Z`).toLocaleDateString("en-GB", { timeZone: "UTC", ...options });
  return `${part({ weekday: "long" })} ${part({ day: "numeric", month: "long", year: "numeric" })}`;
}

function paidButton(payment, primary) {
  const path = `/api/accounts/${payment.account_id}/card-paid`;
  const body = { date: payment.date };
  return h("button", { type: "button", class: primary ? "primary" : "",
    "aria-label": `Paid: ${payment.name}, due ${longDate(payment.date)}`,
    onclick: () => act(async () => {
      await api("POST", path, body);
      offerUndo(payment.name, `${path}/undo`, `Marked ${payment.name} as paid.`, body);
    }) }, "Paid");
}

async function cardPaymentCard(accounts) {
  const cards = accounts.filter((a) => a.type === "credit_card");
  if (!cards.length) return null;
  const { payments: [next, ...others] } = await api("GET", "/api/card-payments");
  const link = (id, text) => h("a", { href: `#/accounts/${id}` }, text);
  const when = (payment) => (payment.days_until < 0 ? "⚠ " : "") + dueWords(payment.days_until);
  const plan = (payment) => payment.payment_pence > 0 && ` · you plan to pay ${fmtGBP(payment.payment_pence)}`;
  const unset = cards.filter((a) => !a.terms || !a.terms.due_day);
  const box = card("Next card payment",
    next && h("div", { class: "row" },
      h("div", {},
        h("p", { class: next.days_until < 0 ? "figure bad" : "figure" }, when(next)),
        h("div", {}, longDate(next.date)),
        h("div", { class: "muted" }, link(next.account_id, next.name), plan(next))),
      paidButton(next, true)),
    others.map((payment) => h("div", { class: "row" },
      h("div", {}, h("strong", { class: payment.days_until < 0 ? "bad" : "" }, when(payment)), " · ",
        link(payment.account_id, payment.name),
        h("div", { class: "muted" }, longDate(payment.date), plan(payment))),
      paidButton(payment, false))),
    unset.length > 0 && h("p", { class: "muted" }, "Add a payment due day for ",
      unset.map((a, i) => [i > 0 && ", ", link(a.id, a.name)]), "."));
  if (next && next.days_until <= DUE_SOON_DAYS) box.classList.add("reminder");
  return box;
}
