"use strict";

/* One-off money in or out, and career breaks. Uses the helpers in app.js, which loads after this file. */

const EVENT_KINDS = [["money_in", "Money in, such as an inheritance"], ["money_out", "Money out, such as a car or deposit"],
  ["break", "Career break or time off"]];

function eventText(event) {
  const amount = fmtGBP(event.amount_pence);
  if (event.kind === "money_in") return `${amount} into ${event.account_name}`;
  if (event.kind === "money_out") return `${amount} out of ${event.account_name}`;
  return `Nothing paid in for ${plural(event.months, "month")}` +
    (event.amount_pence ? `, and ${amount} a month out of ${event.account_name}` : "");
}

function eventForm(accounts) {
  const [kindLabel, kind] = select("What happens", EVENT_KINDS);
  const [nameLabel, name] = field("Name", { required: true, maxlength: 100, placeholder: "e.g. New car" });
  const [dateLabel, date] = field("Date", { required: true, placeholder: "DD/MM/YYYY" });
  const [monthsLabel, months] = field("How many months", { type: "number", min: 1, max: 120, value: 6 });
  const amount = h("input", { inputmode: "decimal", autocomplete: "off" });
  const amountText = h("span", {});
  const amountLabel = h("label", {}, amountText, amount);
  const [accountLabel, account] = select("Account", accounts.map((a) => [a.id, a.name]));
  const show = () => {
    const pause = kind.value === "break";
    monthsLabel.hidden = !pause;
    amountText.textContent = pause ? "Living costs from savings each month (£, optional)" : "Amount in today's money (£)";
    amount.required = !pause;
  };
  kind.addEventListener("change", show);
  show();
  return card("Add an event",
    form(() => api("POST", "/api/events", { kind: kind.value, name: name.value, date: parseDate(date.value),
      amount: amount.value, account_id: account.value, months: kind.value === "break" ? Number(months.value) : null }),
      kindLabel, nameLabel, dateLabel, monthsLabel, amountLabel, accountLabel,
      h("button", { class: "primary" }, "Add event")));
}

async function eventsPage() {
  const { events, accounts } = await api("GET", "/api/events");
  const head = [h("h1", {}, "Events"),
    h("p", { class: "muted" }, "Things to come that change your savings. Portfolio, Goals, Retirement and Scenarios all include them.")];
  if (!accounts.length) {
    return [head, card("Add an account first", h("p", {}, h("a", { href: "#/accounts" }, "Go to Accounts"),
      " and add somewhere for the money to go in or out."))];
  }
  return [head,
    card("Your events", events.length ? events.map((event) => h("div", { class: "row" },
      h("span", {}, h("strong", {}, event.name), h("span", { class: "muted" }, ` · ${fmtDate(event.date)}`),
        h("div", {}, event.account_missing ? h("span", { class: "warning" },
          "⚠ Left out, because its account is no longer there.") : eventText(event)),
        event.passed && h("div", { class: "muted" }, "This date has passed, so it is no longer included. Your balances " +
          "should already show it.")),
      h("button", { type: "button", class: "danger", "aria-label": `Delete ${event.name}`, onclick: () => act(async () => {
        await api("DELETE", `/api/events/${event.id}`);
        offerUndo(event.name, `/api/events/${event.id}/restore`);
      }) }, "Delete"))) : h("p", { class: "muted" }, "None yet.")),
    eventForm(accounts),
    card("Good to know", h("ul", {}, [
      "Amounts are in today's money, and rise with inflation until they happen.",
      "In a career break nothing is paid into any account, including by your employer. Debt payments carry on.",
      "Money comes out of the account you choose. If it does not have enough, Portfolio and Retirement tell you.",
      "Tax is not worked out on money in. Taking money from a Lifetime ISA early can cost 25%, which is not included.",
    ].map((text) => h("li", {}, text))))];
}
