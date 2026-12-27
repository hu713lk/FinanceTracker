"use strict";

/* Holdings, debts and property. Uses the helpers in app.js, which loads after this file. */

const HOLDING_TYPES = ["cash_isa", "stocks_isa", "lifetime_isa", "pension", "stock_plan", "other_holding"];
const DEBT_TYPES = ["credit_card", "loan", "mortgage"];
const HOLDING_KINDS = [["fund", "Fund"], ["share", "Share"], ["gold", "Gold"], ["cash", "Cash"]];

/** Pence per unit as pounds, with at least two decimals and no trailing noise. */
function priceText(pence) {
  const long = (pence / 100).toFixed(8).replace(/0+$/, "");
  return long.length - long.indexOf(".") - 1 < 2 ? (pence / 100).toFixed(2) : long;
}

const unitsText = (units) => units.toLocaleString("en-GB", { maximumFractionDigits: 8 });

/** Gain or loss, with an arrow and a sign so that colour is not the only cue. */
function gainText(pence, percent) {
  if (pence === null) return h("span", { class: "muted" }, "No price yet");
  const share = percent === null || percent === undefined ? "" : ` (${percent > 0 ? "+" : ""}${percent}%)`;
  return h("span", { class: pence > 0 ? "good" : pence < 0 ? "bad" : "muted" },
    `${pence > 0 ? "▲ " : pence < 0 ? "▼ " : ""}${signed(pence)}${share}`);
}

/* Debt terms */

/** The inputs for a debt's terms. read() gives the request body, or null if all are empty. */
function termsFields(type, terms) {
  const isCard = type === "credit_card";
  const [aprLabel, apr] = field("APR (%)", { inputmode: "decimal", value: terms ? terms.apr : "" });
  const [paymentLabel, payment] = field("Monthly payment (£)", { inputmode: "decimal",
    value: terms && terms.monthly_payment_pence ? priceText(terms.monthly_payment_pence) : "" });
  const [extraLabel, extra] = isCard
    ? field("Credit limit (£)", { inputmode: "decimal",
        value: terms && terms.credit_limit_pence ? priceText(terms.credit_limit_pence) : "" })
    : field("Term in months (optional)", { inputmode: "numeric", value: (terms && terms.term_months) || "" });
  const [dueLabel, due] = isCard
    ? field("Payment due day (1 to 31, optional)", { inputmode: "numeric", value: (terms && terms.due_day) || "" })
    : [null, null];

  function read() {
    const [rate, pay, last] = [apr, payment, extra].map((input) => input.value.trim());
    const day = due ? due.value.trim() : "";
    if (!rate && !pay && !last && !day) return null;
    const percent = rate ? Number(rate.replace(/%$/, "")) : 0;
    if (!(percent >= 0 && percent <= 100)) throw new Error("Enter an APR between 0 and 100");
    if (pay && !rate) throw new Error("Enter the APR as well as the monthly payment (0 if none)");
    if (pay && !(parsePence(pay) >= 0)) throw new Error("Enter the monthly payment like 150.00");
    if (isCard && last && !(parsePence(last) > 0)) throw new Error("Enter the credit limit like 3000");
    const months = !isCard && last ? Number(last) : null;
    if (months !== null && !(Number.isInteger(months) && months >= 1 && months <= 1200)) {
      throw new Error("Enter the term as a whole number of months, up to 1200");
    }
    if (day && !(/^\d{1,2}$/.test(day) && Number(day) >= 1 && Number(day) <= 31)) {
      throw new Error("Enter the payment due day as a number from 1 to 31");
    }
    return { apr: percent, monthly_payment: pay || "0", credit_limit: isCard ? last : null,
             term_months: months, due_day: day ? Number(day) : null };
  }
  return { labels: [aprLabel, paymentLabel, extraLabel, dueLabel], read };
}

function utilisationBar(account) {
  if (account.utilisation === null || account.utilisation === undefined) return null;
  const percent = Math.round(account.utilisation * 100);
  return h("div", {},
    h("div", { class: percent >= 100 ? "bar over" : "bar" },
      h("div", { style: `width:${Math.max(0, Math.min(100, percent))}%` })),
    h("p", { class: "muted" }, `${percent}% of the ${fmtGBP(account.terms.credit_limit_pence)} limit used`));
}

function payoffPanel(account) {
  const payment = account.terms.monthly_payment_pence / 100;
  const top = Math.max(500, Math.ceil(payment * 2 / 100) * 100);
  const extra = h("input", { type: "range", min: 0, max: top, step: 10, value: 0,
    "aria-label": "Overpayment each month (£)" });
  const extraText = h("output", {}, "£0");
  const verdict = h("p", { class: "percent", "aria-live": "polite" });
  const detail = h("p", { class: "muted" });
  const [chart, handle] = lineChart("Balance over time",
    [{ label: "Balance", colour: "--series-1", data: [{ x: 0, y: 0 }] }],
    (month) => monthYear(addMonths(new Date(), Math.round(month))));
  let latest = 0;
  let timer;

  async function load() {
    const ticket = ++latest;
    const data = await api("GET", `/api/accounts/${account.id}/payoff?extra=${extra.value}`);
    if (ticket !== latest || !handle.chart) return;
    const { chart: drawn } = handle;
    drawn.data.datasets[0].data = data.series.map((p) => ({ x: p.month, y: p.balance_pence }));
    drawn.data.datasets[0].pointRadius = 0;
    drawn.options.scales.x.min = 0;
    drawn.options.scales.x.max = Math.max(1, data.series.length - 1);
    drawn.options.scales.x.ticks.stepSize = Math.max(1, Math.ceil((data.series.length - 1) / 5));
    drawn.update();
    if (data.months === 0) verdict.textContent = "Nothing owed.";
    else if (data.months === null) verdict.textContent = "Payment too low to ever clear this.";
    else {
      verdict.textContent = `Debt-free in ${data.months} ${data.months === 1 ? "month" : "months"} ` +
        `(${monthYear(addMonths(new Date(), data.months))})`;
    }
    verdict.className = data.months === null ? "percent bad" : "percent";
    detail.textContent = data.months ? `Total interest (estimate): ${fmtGBP(data.total_interest_pence)}` : "";
  }
  extra.addEventListener("input", () => {
    extraText.value = `£${extra.value}`;
    clearTimeout(timer);
    timer = setTimeout(() => act(load, false), 120);
  });
  pending.push(() => act(load, false));   // queued after the chart, so the chart exists
  return card("Paying it off",
    h("p", { class: "muted" }, "An estimate: interest is taken as APR ÷ 12 each month."),
    verdict, detail, chart,
    h("div", { class: "control" }, h("span", {}, "Overpay each month"), extra, extraText));
}

function debtCards(account) {
  const fields = termsFields(account.type, account.terms);
  const terms = card("Payment terms", utilisationBar(account),
    form(async () => {
      const body = fields.read();
      if (!body) throw new Error("Enter the APR and monthly payment");
      await api("PUT", `/api/accounts/${account.id}/terms`, body);
    }, fields.labels, h("button", { class: "primary" }, "Save terms")));
  const payable = account.terms && account.terms.monthly_payment_pence;
  return [terms, payable ? payoffPanel(account)
    : card("Paying it off", h("p", { class: "muted" }, "Save the APR and monthly payment to see when this clears."))];
}

/* Property */

function equityLine(account) {
  if (account.type !== "property") return null;
  if (!account.equity) return h("div", { class: "muted" }, "No mortgage linked");
  return h("div", {}, `Mortgage ${fmtGBP(account.equity.mortgage_pence)} · `,
    h("strong", {}, `Equity ${fmtGBP(account.equity.equity_pence)}`));
}

function mortgageOptions(accounts) {
  return [["", "Not linked"], ...accounts.filter((a) => a.type === "mortgage").map((a) => [a.id, a.name])];
}

async function propertyCard(account, accounts) {
  const linked = await api("GET", `/api/accounts/${account.id}/link-mortgage`);
  const [label, choice] = select("Mortgage", mortgageOptions(accounts), linked.mortgage_id || "");
  return card("Equity",
    h("p", {}, `Value ${fmtGBP(account.current_pence)}`), equityLine(account),
    form(() => api("PUT", `/api/accounts/${account.id}/link-mortgage`, { mortgage_id: choice.value }),
      label, h("button", {}, "Save link")));
}

/* Holdings */

function holdingRows(holding) {
  const extra = h("td", { colspan: 7 });
  const drawer = h("tr", { hidden: true }, extra);
  let open = "";
  const toggle = (name, build) => h("button", { type: "button", onclick: () => {
    open = open === name ? "" : name;
    drawer.hidden = !open;
    extra.replaceChildren(...(open ? [build()] : []));
  } }, name);
  const path = `/api/holdings/${holding.id}`;
  const priceForm = () => {
    const [label, price] = field(`Price of ${holding.name} per unit (£)`, { inputmode: "decimal", required: true,
      value: holding.has_price ? priceText(holding.price_pence) : "" });
    return form(() => api("POST", "/api/holdings/prices",
      { date: localISO(new Date()), prices: { [holding.id]: price.value } }),
      label, h("button", { class: "primary" }, "Save price"));
  };
  const buyForm = () => {
    const [unitsLabel, units] = field("Units bought", { inputmode: "decimal", required: true });
    const [costLabel, cost] = field("Amount paid (£)", { inputmode: "decimal", required: true });
    return form(() => api("POST", `${path}/purchase`, { units: units.value, cost: cost.value }),
      unitsLabel, costLabel, h("button", { class: "primary" }, "Add to holding"));
  };
  const sellForm = () => {
    const [label, units] = field(`Units sold (you hold ${unitsText(holding.units)})`,
      { inputmode: "decimal", required: true });
    return form(() => api("POST", `${path}/sell`, { units: units.value }),
      label, h("button", { class: "primary" }, "Sell"));
  };
  return [
    h("tr", {},
      h("td", {}, holding.name),
      h("td", {}, `${unitsText(holding.units)} ${holding.unit_label}`),
      h("td", {}, holding.has_price ? `£${priceText(holding.price_pence)}` : "–"),
      h("td", { class: "money" }, fmtGBP(holding.value_pence)),
      h("td", { class: "money" }, fmtGBP(holding.cost_pence)),
      h("td", { class: "money" }, gainText(holding.gain_pence, holding.gain_percent)),
      h("td", { class: "actions" }, toggle("Price", priceForm), toggle("Buy more", buyForm),
        toggle("Sell", sellForm),
        h("button", { type: "button", class: "danger", "aria-label": `Delete holding ${holding.name}`,
          onclick: () => act(async () => {
            await api("DELETE", path);
            offerUndo(holding.name, `${path}/restore`);
          }) }, "Delete"))),
    drawer,
  ];
}

function addHoldingForm(account) {
  let kind = "fund";
  const [nameLabel, name] = field("Holding name", { required: true });
  const [unitsLabel, units] = field("Units", { inputmode: "decimal", required: true });
  const [unitLabel, unit] = field("Unit label", { placeholder: "units" });
  const [costLabel, cost] = field("Amount paid (£)", { inputmode: "decimal", required: true });
  const [priceLabel, price] = field("Price per unit now (£, optional)", { inputmode: "decimal" });
  const chips = HOLDING_KINDS.map(([value, text]) => h("button", { type: "button", class: "chip",
    "aria-pressed": String(value === kind),
    onclick: () => {
      kind = value;
      chips.forEach((chip, i) => chip.setAttribute("aria-pressed", String(HOLDING_KINDS[i][0] === kind)));
      if (kind === "gold" && !unit.value) unit.value = "grams";
    } }, text));
  return h("details", { open: !account.has_holdings }, h("summary", {}, "Add holding"),
    h("div", { class: "chips", role: "group", "aria-label": "Kind of holding" }, chips),
    form(async () => {
      if (price.value.trim() && parseUnitPrice(price.value) === null) throw new Error("Enter a price like 65.43");
      const { id } = await api("POST", `/api/accounts/${account.id}/holdings`,
        { name: name.value, kind, units: units.value, unit_label: unit.value, cost: cost.value });
      if (price.value.trim()) {
        await api("POST", "/api/holdings/prices", { date: localISO(new Date()), prices: { [id]: price.value } });
      }
    }, nameLabel, unitsLabel, unitLabel, costLabel, priceLabel, h("button", { class: "primary" }, "Add holding")));
}

async function holdingsCard(account) {
  const { holdings } = await api("GET", `/api/accounts/${account.id}/holdings`);
  const priced = holdings.filter((x) => x.has_price);
  const total = (key) => priced.reduce((sum, x) => sum + x[key], 0);
  const value = total("value_pence"), cost = total("cost_pence");
  const missing = holdings.length - priced.length;
  return card("Holdings",
    holdings.length ? [
      h("p", { class: "percent goal-percent" }, `Value ${fmtGBP(value)} · Cost ${fmtGBP(cost)} · Gain `,
        gainText(value - cost, cost ? Math.round((value - cost) * 10000 / cost) / 100 : null)),
      missing > 0 && h("p", { class: "warning" },
        `${missing} with no price yet, counted as £0 in the balance until you enter one.`),
      h("div", { class: "scroll" }, h("table", { class: "holdings" },
        h("tr", {}, ["Name", "Units", "Price", "Value", "Cost", "Gain", ""].map((t) => h("th", {}, t))),
        holdings.map(holdingRows))),
    ] : h("p", { class: "muted" }, "Optional. Once a holding has a price, this account's balance is the " +
      "total of its holdings, replacing the figure you typed."),
    addHoldingForm(account));
}

/* Dashboard */

async function investmentsCard() {
  const data = await api("GET", "/api/holdings/summary");
  if (!data.holdings) return null;
  const percent = data.cost_pence ? Math.round(data.gain_pence * 10000 / data.cost_pence) / 100 : null;
  return card("Investments",
    bigMoney(data.value_pence),
    h("p", {}, `Cost ${fmtGBP(data.cost_pence)} · Gain `, gainText(data.gain_pence, percent)),
    data.unpriced > 0 && h("p", { class: "muted" }, `${data.unpriced} with no price yet, not counted here.`));
}

function propertiesCard(accounts) {
  const properties = accounts.filter((a) => a.type === "property");
  if (!properties.length) return null;
  return card("Property", properties.map((a) => h("div", { class: "row" },
    h("span", {}, typeIcon(a.type), h("a", { href: `#/accounts/${a.id}` }, a.name)),
    h("span", {}, `Value ${fmtGBP(a.current_pence)}`, equityLine(a)))));
}
