"use strict";

const TYPE_NAMES = {
  current_savings: "Current and savings", cash_isa: "Cash ISA",
  stocks_isa: "Stocks and shares ISA", lifetime_isa: "Lifetime ISA", pension: "Pension",
  stock_plan: "Stock plan", other_holding: "Other holding", credit_card: "Credit card",
  loan: "Loan", mortgage: "Mortgage", property: "Property",
};

const view = document.getElementById("view");
const banner = document.getElementById("error");
let charts = [];
let pending = [];      // work that needs the new page to be on screen
let renderCount = 0;
let notice = "";       // shown once on the next dashboard
let added = "";        // name of the account just added

async function api(method, path, body) {
  const options = { method, headers: {} };
  if (method !== "GET") {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body || {});
  }
  let response;
  try {
    response = await fetch(path, options);
  } catch (err) {
    throw new Error("Cannot reach the app. Is the launcher window still open?");
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw Object.assign(new Error(data.error || "Something went wrong"),
      { fields: data.fields, priceFields: data.price_fields });
  }
  return data;
}

const gbp = new Intl.NumberFormat("en-GB", { style: "currency", currency: "GBP" });
const fmtGBP = (pence) => gbp.format(pence / 100);
/** A headline amount, with the pence smaller so the pounds stand out. */
function bigMoney(pence, tone = "") {
  const [pounds, rest] = fmtGBP(pence).split(".");
  return h("p", { class: `figure ${tone}` }, pounds, h("span", { class: "pence" }, `.${rest}`));
}
const fmtDate = (iso) => iso.split("-").reverse().join("/");
const pad = (n) => String(n).padStart(2, "0");
const localISO = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
const todayText = () => fmtDate(localISO(new Date()));

/** DD/MM/YYYY from the screen to the YYYY-MM-DD the server stores. */
function parseDate(text) {
  const match = /^\s*(\d{1,2})\/(\d{1,2})\/(\d{4})\s*$/.exec(text);
  if (!match) throw new Error("Enter a date as DD/MM/YYYY");
  return `${match[3]}-${pad(match[2])}-${pad(match[1])}`;
}

/** Builds elements. Text is always added as text, never as HTML. */
function h(tag, attrs, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (key.startsWith("on")) el.addEventListener(key.slice(2), value);
    else if (value !== false && value != null) el.setAttribute(key, value === true ? "" : value);
  }
  el.append(...children.flat(Infinity).filter((c) => c != null && c !== false));
  return el;
}

function showError(err) {
  banner.textContent = err.message;
  banner.hidden = false;
  window.scrollTo(0, 0);
}

/** Runs an action, then redraws the page unless told not to. */
async function act(action, redraw = true) {
  banner.hidden = true;
  try {
    await action();
    if (redraw) await render();
  } catch (err) {
    showError(err);
  }
}

function field(label, attrs) {
  const input = h("input", attrs);
  return [h("label", {}, label, input), input];
}

function select(label, options, value) {
  const input = h("select", {}, options.map(([v, text]) => h("option", { value: v }, text)));
  if (value != null) input.value = value;
  return [h("label", {}, label, input), input];
}

function form(onSubmit, ...children) {
  return h("form", {
    onsubmit: (event) => { event.preventDefault(); act(onSubmit); },
  }, children);
}

const card = (title, ...children) => h("section", { class: "card" }, title && h("h2", {}, title), children);
const colour = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

function paint(chart, series) {
  series.forEach((s, i) => {
    const set = chart.data.datasets[i];
    set.borderColor = set.pointBackgroundColor = colour(s.colour);
    set.backgroundColor = colour(s.colour);
  });
  for (const axis of Object.values(chart.options.scales)) {
    axis.grid.color = colour("--line");
    axis.ticks.color = colour("--muted");
  }
  chart.options.plugins.legend.labels.color = colour("--text");
}

/** Trusted, escaped markup from icons.js as an element. */
function graphic(markup) {
  const holder = document.createElement("template");
  holder.innerHTML = markup;
  return holder.content.firstChild;
}

const typeIcon = (type) => graphic(icon(type));

/** A chart over {x, y} points with y in pence. */
function lineChart(label, series, formatX, mode = "index") {
  const canvas = h("canvas", { role: "img", "aria-label": label });
  const handle = { chart: null };
  // Without a minimum width a single point gets an axis spanning years.
  const xs = series.flatMap((s) => s.data.map((p) => p.x));
  const low = Math.min(...xs), high = Math.max(...xs);
  const pad = Math.max(0, (6 - (high - low)) / 2);
  pending.push(() => {
    const axis = () => ({ grid: {}, ticks: {}, border: { display: false } });
    handle.chart = new Chart(canvas, {
      type: "line",
      data: {
        datasets: series.map((s) => ({
          label: s.label, data: s.data, borderWidth: 2, borderDash: s.dash ? [6, 4] : [],
          pointRadius: s.data.length > 30 ? 0 : 4, pointHoverRadius: 6, clip: 8,
        })),
      },
      options: {
        responsive: true, maintainAspectRatio: false, animation: false,
        interaction: { mode, axis: "x", intersect: false },
        plugins: {
          legend: { display: series.length > 1, labels: { usePointStyle: true, pointStyle: "line" } },
          tooltip: { callbacks: {
            title: (items) => formatX(items[0].parsed.x),
            label: (item) => `${item.dataset.label}: ${fmtGBP(item.parsed.y)}`,
          } },
        },
        scales: {
          x: { ...axis(), grid: { display: false }, type: "linear", min: low - pad, max: high + pad,
               ticks: { maxTicksLimit: 6, precision: 0, includeBounds: false, callback: (v) => formatX(v) } },
          y: { ...axis(), ticks: { callback: (v) => gbp.format(v / 100).replace(/\.00$/, "") } },
        },
      },
    });
    paint(handle.chart, series);
    handle.chart.update();
    charts.push({ chart: handle.chart, series });
  });
  return [h("div", { class: "chart" }, canvas), handle];
}

const DAY = 86400000;
const datePoint = (iso, pence) => ({ x: Date.parse(iso) / DAY, y: pence });
const dayLabel = (x) => fmtDate(new Date(Math.round(x) * DAY).toISOString().slice(0, 10));

/* Chart periods */

const PERIODS = [["1y", "1Y"], ["5y", "5Y"], ["all", "All"]];

function savedPeriod() {
  return sessionStorage.getItem("period") || "all";
}

/** A balance chart with 1Y, 5Y and All buttons. Only the chart redraws, not the page. */
async function periodChart(title, label, load) {
  const box = h("div", {});
  let handle;
  let latest = 0;
  const buttons = PERIODS.map(([period, text]) => h("button", { type: "button",
    "aria-pressed": String(period === savedPeriod()),
    onclick: () => act(async () => {
      const ticket = ++latest;
      const points = await load(period);
      if (ticket !== latest) return;
      sessionStorage.setItem("period", period);
      buttons.forEach((b, i) => b.setAttribute("aria-pressed", String(PERIODS[i][0] === period)));
      show(points, period);
      pending.splice(0).forEach((draw) => draw());
    }, false) }, text));
  function show(points, period) {
    if (handle && handle.chart) {
      charts = charts.filter(({ chart }) => chart !== handle.chart);
      handle.chart.destroy();
    }
    handle = null;
    if (!points.length) {
      box.replaceChildren(h("p", { class: "muted" },
        period === "all" ? "Enter a balance to start the chart." : "No data for this period"));
      return;
    }
    const [element, drawn] = lineChart(title, [{ label, colour: "--series-1", data: points }], dayLabel);
    handle = drawn;
    box.replaceChildren(element);
  }
  show(await load(savedPeriod()), savedPeriod());
  return [h("div", { class: "periods", role: "group", "aria-label": "Time period" }, buttons), box];
}

/* Dashboard */

function changeSinceLastMonth(data) {
  const now = new Date();
  // The same day last month, or that month's last day if it is shorter.
  const lastDay = new Date(now.getFullYear(), now.getMonth(), 0).getDate();
  const then = localISO(new Date(now.getFullYear(), now.getMonth() - 1, Math.min(now.getDate(), lastDay)));
  const earlier = data.history.filter((point) => point.date <= then).pop();
  if (!earlier) return "No balance from a month ago to compare with yet";
  const change = data.net_pence - earlier.net_pence;
  return `${change > 0 ? "Up " : change < 0 ? "Down " : "No change: "}${fmtGBP(Math.abs(change))} since last month`;
}

function reminder(days, accounts) {
  if (!accounts.length || (days !== null && days <= 28)) return null;
  const text = days === null ? "You have not recorded any balances yet. " : `It's been ${days} days. `;
  return h("section", { class: "card reminder" }, text, h("a", { href: "#/checkin" }, "Start your check-in"));
}

/** What you own above what you owe, to one scale. The rest of the lower bar is your net worth. */
function balanceBeam(data) {
  const all = Object.entries(TYPE_NAMES).filter(([type]) => type in data.by_type).map(([type, name]) => {
    const pence = data.by_type[type], debt = DEBT_TYPES.includes(type);
    // Below zero it belongs on the other side: an overdraft is owed, a card in credit is owned.
    return { name: pence >= 0 ? name : `${name} (${debt ? "in credit" : "overdrawn"})`, pence: Math.abs(pence),
      owed: debt === pence >= 0, colour: `var(--type-${type})` };
  });
  const own = all.filter((p) => !p.owed), owe = all.filter((p) => p.owed);
  const [assets, debts] = [own, owe].map((list) => list.reduce((sum, p) => sum + p.pence, 0));
  const scale = Math.max(assets, debts, 1);
  const width = (pence) => `width:${Math.max(0, pence) / scale * 100}%`;
  const bar = (list, label, rest) => h("div", { class: "beam-bar", role: "img", "aria-label": label },
    list.filter((p) => p.pence > 0).map((p) => h("span", { title: `${p.name}: ${fmtGBP(p.pence)}`,
      style: `${width(p.pence)};background:${p.colour}` })), rest);
  const net = data.net_pence;
  const table = (list) => h("table", {}, list.map((p) => h("tr", {},
    h("td", {}, h("span", { class: "swatch", style: `background:${p.colour}` }), p.name),
    h("td", { class: "money" }, fmtGBP(p.pence)))));
  const el = h("div", { class: "beam" },
    h("div", { class: "beam-label" }, h("span", {}, "You own"), h("strong", {}, fmtGBP(assets))),
    bar(own, `You own ${fmtGBP(assets)}`),
    h("div", { class: "beam-label" }, h("span", {}, "You owe"), h("strong", {}, fmtGBP(debts))),
    bar(owe, `You owe ${fmtGBP(debts)}`, net > 0 && h("span", { class: "yours", title: `Net worth: ${fmtGBP(net)}`,
      style: "flex:1" }, net / scale > 0.25 && "Net worth")));
  return [el, h("div", { class: "split" }, table(own), owe.length ? table(owe)
    : h("p", { class: "muted" }, "No debts."))];
}

async function dashboard() {
  const [data, { accounts }, checkin] = await Promise.all([
    api("GET", "/api/networth"), api("GET", "/api/accounts"), api("GET", "/api/checkin")]);
  const saved = notice && h("p", { class: "card success", role: "status" }, notice);
  notice = "";
  const heading = h("div", { class: "toolbar" }, h("h1", {}, "Dashboard"),
    accounts.length ? h("a", { class: "button", href: "#/checkin" }, "Monthly check-in") : null);
  const goals = await goalCard(data.net_pence, accounts.length > 0);
  if (!accounts.length) return [heading, saved, welcomeCard(), goals];
  const history = await periodChart("Net worth over time", "Net worth", async (period) =>
    (await api("GET", `/api/networth?period=${period}`)).history.map((p) => datePoint(p.date, p.net_pence)));
  const hero = card("Net worth", bigMoney(data.net_pence), h("p", { class: "muted" }, changeSinceLastMonth(data)),
    balanceBeam(data));
  hero.classList.add("hero");
  // Once balances exist, "Coming up" says when the next check-in is due.
  return [heading, saved, checkin.days_since_update === null && reminder(null, accounts),
    hero, h("div", { class: "pair" }, await cardPaymentCard(accounts), await comingUpCard(accounts), await onPlanCard(), await investmentsCard(),
      propertiesCard(accounts)), card("Net worth over time", history), goals];
}

/* Accounts */

const typeOptions = Object.entries(TYPE_NAMES);

function accountRow(account) {
  const extra = h("div", {});
  const toggle = (name, build) => () => {
    const open = extra.dataset.open === name;
    extra.dataset.open = open ? "" : name;
    extra.replaceChildren(...(open ? [] : [build()]));
  };
  const balanceForm = () => {
    const [dateLabel, date] = field("Date", { value: todayText(), required: true });
    const [amountLabel, amount] = field(account.is_liability ? "Amount owed (£)" : "Balance (£)",
      { inputmode: "decimal", required: true });
    return form(() => api("POST", `/api/accounts/${account.id}/snapshots`,
      { date: parseDate(date.value), amount: amount.value }),
      dateLabel, amountLabel, h("button", { class: "primary" }, "Save balance"));
  };
  const editForm = () => {
    const [nameLabel, name] = field("Name", { value: account.name, required: true });
    const [typeLabel, type] = select("Type", typeOptions, account.type);
    const [providerLabel, provider] = field("Provider", { value: account.provider });
    return form(() => api("PUT", `/api/accounts/${account.id}`,
      { name: name.value, type: type.value, provider: provider.value }),
      nameLabel, typeLabel, providerLabel, h("button", { class: "primary" }, "Save"),
      h("button", { type: "button", class: "danger", onclick: () => act(async () => {
        await api("DELETE", `/api/accounts/${account.id}`);
        offerUndo(account.name, `/api/accounts/${account.id}/restore`);
        if (location.hash !== "#/accounts") location.hash = "#/accounts";
      }) }, "Delete account"));
  };
  return h("div", {},
    h("div", { class: "row account" },
      h("div", { class: "with-icon" }, typeIcon(account.type),
        h("a", { class: "account-name", href: `#/accounts/${account.id}` }, account.name),
        h("div", { class: "muted" }, [TYPE_NAMES[account.type], account.provider].filter(Boolean).join(", ")),
        equityLine(account)),
      h("div", { class: "account-money" }, fmtGBP(account.current_pence)),
      h("div", { class: "account-buttons" },
        account.has_holdings ? h("a", { href: `#/accounts/${account.id}` }, "Update prices")
          : h("button", { type: "button", onclick: toggle("balance", balanceForm) }, "Update balance"),
        h("button", { type: "button", onclick: toggle("edit", editForm) }, "Edit"))),
    extra);
}

async function accountsPage() {
  const { accounts } = await api("GET", "/api/accounts");
  const inOrder = typeOptions.flatMap(([type]) => accounts.filter((a) => a.type === type));
  const groups = [["What you own", false], ["What you owe", true]].map(([title, owed]) => {
    const rows = inOrder.filter((a) => a.is_liability === owed);
    return rows.length ? card(title, rows.map(accountRow)) : null;
  });
  return [h("h1", {}, "Accounts"),
    accounts.length ? groups : h("p", { class: "muted" }, "No accounts yet. Add one below."),
    card("Add account", guidedAdd(accounts))];
}

/** Pick a type, then name, provider and opening balance in one step. */
function guidedAdd(accounts) {
  const box = h("div", {});
  const tiles = () => h("div", { class: "type-tiles" }, typeOptions.map(([type, name]) =>
    h("button", { type: "button", class: "type-tile", "aria-pressed": "false", onclick: () => details(type) },
      typeIcon(type), name)));
  const details = (type) => {
    const picker = tiles();
    picker.children[typeOptions.findIndex(([t]) => t === type)].setAttribute("aria-pressed", "true");
    const [nameLabel, name] = field("Name", { required: true });
    const [providerLabel, provider] = field("Provider (optional)", { list: "providers", autocomplete: "off" });
    const debt = DEBT_TYPES.includes(type);
    const [amountLabel, amount] = field(debt ? "Amount owed (£, optional)" : "Opening balance (£, optional)", {});
    const terms = debt ? termsFields(type, null) : null;
    const [mortgageLabel, mortgage] = type === "property"
      ? select("Mortgage (optional)", mortgageOptions(accounts)) : [null, null];
    box.replaceChildren(picker, form(async () => {
      const body = terms && terms.read();   // checked first, so a mistake adds nothing
      const { id } = await api("POST", "/api/accounts", { name: name.value, type, provider: provider.value,
        opening_balance: amount.value, date: localISO(new Date()) });
      added = name.value.trim();
      if (body) await api("PUT", `/api/accounts/${id}/terms`, body);
      if (mortgage && mortgage.value) {
        await api("PUT", `/api/accounts/${id}/link-mortgage`, { mortgage_id: mortgage.value });
      }
    }, nameLabel, providerLabel, amountLabel, terms && terms.labels, mortgageLabel,
      h("button", { class: "primary" }, "Add account"),
      h("datalist", { id: "providers" }, PROVIDERS.map((p) => h("option", { value: p })))));
    name.focus();
  };
  if (added) {
    box.append(h("p", { class: "success", role: "status" }, `Added ${added}. `,
      h("button", { type: "button", onclick: () => {
        added = "";
        box.replaceChildren(tiles());
        box.querySelector("button").focus();
      } }, "Add another")));
  } else {
    box.append(tiles());
  }
  return box;
}

/* Account detail and projection */

const PROJECTABLE = [...HOLDING_TYPES, "property"];

function projectionPanel(account, assumed) {
  const inputs = {};
  const control = (key, label, value, min, max, step) => {
    const number = h("input", { type: "number", value, min, max, step: "any", "aria-label": label });
    const slider = h("input", { type: "range", min, max, step, value, "aria-label": `${label} slider` });
    slider.addEventListener("input", () => { number.value = slider.value; update(); });
    number.addEventListener("input", () => { slider.value = number.value; update(); });
    inputs[key] = number;
    return h("div", { class: "control" }, h("span", {}, label), slider, number);
  };
  const start = h("input", { inputmode: "decimal", value: (account.current_pence / 100).toFixed(2), oninput: () => update() });
  const adjust = h("input", { type: "checkbox", onchange: () => update() });
  const results = h("p", { "aria-live": "polite" });
  const note = h("p", { class: "warning", role: "alert" });
  const names = [["low", "Low", "--series-2"], ["base", "Base", "--series-1"], ["high", "High", "--series-3"]];
  const empty = names.map(([, label, colourName]) => ({ label, colour: colourName, data: [{ x: 0, y: 0 }] }));
  const monthLabel = (month) => `Year ${+(month / 12).toFixed(1)}`;
  const [chart, handle] = lineChart("Projected value, low, base and high", empty, monthLabel);
  let latest = 0;
  let timer;

  async function load() {
    const ticket = ++latest;
    const query = new URLSearchParams({
      balance: start.value, rate: inputs.rate.value, contribution: inputs.contribution.value || "0",
      years: inputs.years.value, inflation: adjust.checked ? inputs.inflation.value : "0",
    });
    try {
      const data = await api("GET", `/api/projection?${query}`);
      if (ticket !== latest || !handle.chart) return;
      const months = data.base.length - 1;
      names.forEach(([key], i) => {
        handle.chart.data.datasets[i].data = data[key].map((p) => ({ x: p.month, y: p.balance_pence }));
        handle.chart.data.datasets[i].pointRadius = 0;
      });
      handle.chart.options.scales.x.min = 0;
      handle.chart.options.scales.x.max = Math.max(1, months);
      handle.chart.options.scales.x.ticks.stepSize = 12 * Math.max(1, Math.ceil(months / 72));
      handle.chart.update();
      const rate = Number(inputs.rate.value);
      results.textContent = `After ${months / 12} years: ` + names.map(([key, label]) => {
        const shift = key === "low" ? -2 : key === "high" ? 2 : 0;
        const used = Math.min(100, Math.max(-99, rate + shift));
        return `${label} (${+used.toFixed(2)}%) ${fmtGBP(data[key][months].balance_pence)}`;
      }).join(" · ") + (adjust.checked ? " in today's money" : "");
      note.textContent = "";
    } catch (err) {
      if (ticket !== latest) return;
      note.textContent = err.message;
      results.textContent = "";
    }
  }
  function update() {
    clearTimeout(timer);
    timer = setTimeout(load, 120);
  }

  const savedNote = h("span", { class: "muted", role: "status" });
  const saveButton = () => h("button", { type: "button", onclick: () => act(async () => {
    savedNote.textContent = "";
    if (!inputs.rate.value.trim()) throw new Error("Enter a growth rate");
    await api("PUT", `/api/accounts/${account.id}/assumptions`,
      { annual_rate: Number(inputs.rate.value), monthly_contribution: inputs.contribution.value || "0" });
    savedNote.textContent = " Saved";
  }, false) }, "Save as this account's assumptions");
  const panel = card("Projection",
    h("p", { class: "muted" }, "Assumptions, not a forecast. Low and high are 2% either side of your rate."),
    h("div", { class: "control" }, h("span", {}, "Starting balance (£)"), start),
    control("rate", "Annual growth rate (%)", assumed.annual_rate, -10, 15, 0.1),
    control("contribution", "Monthly contribution (£)", assumed.monthly_contribution_pence / 100, 0, 2000, 10),
    control("years", "Years", 10, 0, 60, 1),
    h("label", { style: "flex-direction:row;gap:8px" }, adjust, "Adjust for inflation"),
    control("inflation", "Inflation rate (%)", 2.5, 0, 15, 0.1),
    assumed.projected_monthly_pence !== undefined && h("p", { class: "muted" },
      `The portfolio and goals use ${fmtGBP(assumed.projected_monthly_pence)} a month for this account, ` +
      (assumed.from_income ? "worked out on the Income page." : "from regular payments and employer contributions.")),
    note, results, chart, saveButton(), savedNote);
  pending.push(load);   // queued after the chart, so the chart exists
  return panel;
}

async function accountPage(id) {
  const { accounts } = await api("GET", "/api/accounts");
  const account = accounts.find((a) => a.id === Number(id));
  if (!account) return [h("p", {}, "That account no longer exists. "), h("a", { href: "#/accounts" }, "Back to accounts")];
  const { snapshots } = await api("GET", `/api/accounts/${account.id}/snapshots`);
  const history = snapshots.length
    ? [await periodChart("Balance history", "Balance", async (period) =>
        (await api("GET", `/api/accounts/${account.id}/snapshots?period=${period}`))
          .snapshots.map((s) => datePoint(s.date, s.pence))),
       h("details", {}, h("summary", {}, "Show as a table"), h("table", {},
         [...snapshots].reverse().map((s) => h("tr", {},
           h("td", {}, fmtDate(s.date)), h("td", { class: "money" }, fmtGBP(s.pence))))))]
    : h("p", { class: "muted" }, "No balances yet. Use Update balance above.");
  const assumed = PROJECTABLE.includes(account.type)
    ? await api("GET", `/api/accounts/${account.id}/assumptions`) : null;
  return [h("h1", {}, account.name),
    card(account.is_liability ? "Owed now" : "Balance now", accountRow(account)),
    HOLDING_TYPES.includes(account.type) && await holdingsCard(account),
    account.type === "property" && await propertyCard(account, accounts),
    account.is_liability && debtCards(account),
    account.type === "pension" && await pensionCard(account),
    !account.is_liability && account.type !== "property" && await recurringCard(account),
    card("Balance history", history),
    assumed && projectionPanel(account, assumed),
    await notesCard(account)];
}

/* ISA allowance */

async function isaPage() {
  const data = await api("GET", "/api/isa");
  const percent = Math.min(100, data.used_pence / data.allowance_pence * 100);
  const used = Math.round(data.used_pence / data.allowance_pence * 100);
  const summary = card(`Tax year ${data.tax_year}`,
    h("div", { class: data.over_allowance ? "ring-row over" : "ring-row" },
      graphic(ring(percent, `${used}% of the ISA allowance used`)),
      h("span", { class: "percent" }, `${used}%`)),
    bigMoney(data.used_pence),
    h("p", { class: "muted" }, `used of ${fmtGBP(data.allowance_pence)}. ${fmtGBP(data.remaining_pence)} remaining.`),
    data.over_allowance && h("p", { class: "warning" },
      `Warning: you are ${fmtGBP(data.used_pence - data.allowance_pence)} over the ISA allowance.`));
  const { lifetime } = data;
  const lifetimeCard = lifetime && card("Lifetime ISA",
    h("p", {}, `${fmtGBP(lifetime.used_pence)} paid in of the ${fmtGBP(lifetime.allowance_pence)} yearly limit, ` +
      `for a government bonus of ${fmtGBP(lifetime.bonus_pence)}. Both count within the tax year ${data.tax_year}.`),
    lifetime.over_allowance && h("p", { class: "warning" },
      `⚠ You are ${fmtGBP(lifetime.used_pence - lifetime.allowance_pence)} over the Lifetime ISA limit.`),
    h("p", { class: "muted" }, "Record only what you pay in, not the bonus. It is part of your overall ISA allowance."));
  if (!data.by_account.length) {
    return [h("h1", {}, "ISA allowance"), summary, card("No ISA accounts yet",
      h("p", {}, h("a", { href: "#/accounts" }, "Add a Cash, Stocks and shares or Lifetime ISA")))];
  }
  const [accountLabel, account] = select("ISA account", data.by_account.map((a) => [a.account_id, a.name]));
  const [dateLabel, date] = field("Date", { value: todayText(), required: true });
  const [amountLabel, amount] = field("Amount (£)", { inputmode: "decimal", required: true });
  return [h("h1", {}, "ISA allowance"), summary, lifetimeCard,
    card("By account", h("table", {}, data.by_account.map((a) => h("tr", {},
      h("td", {}, a.name), h("td", { class: "money" }, fmtGBP(a.used_pence)))))),
    card("Add contribution",
      form(() => api("POST", `/api/accounts/${account.value}/contributions`,
        { date: parseDate(date.value), amount: amount.value }),
        accountLabel, dateLabel, amountLabel, h("button", { class: "primary" }, "Add contribution")),
      h("p", { class: "muted" }, "To correct a mistake, add the same amount with a minus sign."))];
}

/* Pots */

function potCard(pot, accounts) {
  const [amountLabel, amount] = field("Amount (£)", { inputmode: "decimal", required: true });
  const move = (sign) => act(() => {
    const value = amount.value.replace(/^\s*-/, "");
    return api("POST", `/api/pots/${pot.id}/add`, { amount: sign + value });
  });
  const linked = accounts.find((a) => a.id === pot.account_id);
  const [nameLabel, name] = field("Name", { value: pot.name, required: true });
  const [targetLabel, target] = field("Target (£)", { value: (pot.target_pence / 100).toFixed(2), required: true });
  const [dateLabel, date] = field("Target date", { value: fmtDate(pot.target_date), required: true });
  const [linkLabel, link] = select("Earmarked in", accountOptions(accounts), pot.account_id || "");
  return card(pot.name,
    h("div", { class: "ring-row" }, graphic(ring(pot.percent, `${pot.name}: ${pot.percent}% saved`)),
      h("span", { class: "percent" }, `${pot.percent}%`)),
    h("p", {}, `${fmtGBP(pot.saved_pence)} of ${fmtGBP(pot.target_pence)} by ${fmtDate(pot.target_date)}`,
      linked ? ` · in ${linked.name}` : ""),
    h("p", {}, pot.saved_pence >= pot.target_pence ? "Target reached."
      : h("strong", {}, `${fmtGBP(pot.monthly_needed_pence)} per month needed`)),
    form(() => api("POST", `/api/pots/${pot.id}/add`, { amount: amount.value.replace(/^\s*-/, "") }),
      amountLabel, h("button", { class: "primary" }, "Add"),
      h("button", { type: "button", onclick: () => move("-") }, "Withdraw")),
    h("details", {}, h("summary", {}, "Edit or delete"),
      form(() => api("PUT", `/api/pots/${pot.id}`, {
        name: name.value, target: target.value, target_date: parseDate(date.value), account_id: link.value }),
        nameLabel, targetLabel, dateLabel, linkLabel, h("button", {}, "Save"),
        h("button", { type: "button", class: "danger", onclick: () => act(async () => {
          await api("DELETE", `/api/pots/${pot.id}`);
          offerUndo(pot.name, `/api/pots/${pot.id}/restore`);
        }) }, "Delete pot"))));
}

const accountOptions = (accounts) => [["", "Not linked"],
  ...accounts.filter((a) => !a.is_liability).map((a) => [a.id, a.name])];

async function potsPage() {
  const [{ pots }, { accounts }, presets] = await Promise.all([
    api("GET", "/api/pots"), api("GET", "/api/accounts"), api("GET", "/api/presets")]);
  const [nameLabel, name] = field("Name", { required: true });
  const [targetLabel, target] = field("Target (£)", { inputmode: "decimal", required: true });
  const [dateLabel, date] = field("Target date", { placeholder: "DD/MM/YYYY", required: true });
  const [linkLabel, link] = select("Earmarked in (optional)", accountOptions(accounts));
  return [h("h1", {}, "Pots"),
    h("p", { class: "muted" }, "Pots are goals. They label money you already have and never move it."),
    pots.length ? pots.map((pot) => potCard(pot, accounts)) : h("p", {}, "No pots yet. Create your first one below."),
    card("New pot", h("div", { class: "chips" }, presets.pots.map((preset) =>
      h("button", { type: "button", class: "chip", onclick: () => { name.value = preset; target.focus(); } }, preset))),
      form(() => api("POST", "/api/pots", {
      name: name.value, target: target.value, target_date: parseDate(date.value), account_id: link.value }),
      nameLabel, targetLabel, dateLabel, linkLabel, h("button", { class: "primary" }, "Create pot")))];
}

/* Settings */

async function readCsv(file) {
  const bytes = await file.arrayBuffer();
  try {
    return new TextDecoder("utf-8", { fatal: true }).decode(bytes);
  } catch (err) {
    return new TextDecoder("windows-1252").decode(bytes);   // Excel and many banks
  }
}

async function settingsPage() {
  const [{ accounts }, deleted] = await Promise.all([api("GET", "/api/accounts"), api("GET", "/api/deleted")]);
  const removed = [...deleted.accounts.map((a) => ({ ...a, kind: "accounts", what: "Account" })),
    ...deleted.pots.map((p) => ({ ...p, kind: "pots", what: "Pot" })),
    ...deleted.targets.map((t) => ({ ...t, kind: "targets", what: "Goal" })),
    ...deleted.holdings.map((t) => ({ ...t, kind: "holdings", what: "Holding" })),
    ...deleted.recurring.map((t) => ({ ...t, kind: "recurring", what: "Regular payment" })),
    ...deleted.notes.map((t) => ({ ...t, kind: "notes", what: "Note" }))];
  const settings = await api("GET", "/api/settings");
  const [allowanceLabel, allowance] = field("Pension annual allowance (£)", { inputmode: "decimal",
    required: true, value: priceText(settings.pension_annual_allowance_pence) });
  const [accountLabel, account] = select("Account", accounts.map((a) => [a.id, a.name]));
  const [fileLabel, file] = field("CSV file", { type: "file", accept: ".csv,text/csv", required: true });
  const result = h("div", { "aria-live": "polite" });
  const importForm = h("form", { onsubmit: (event) => {
    event.preventDefault();
    act(async () => {
      result.replaceChildren();
      const data = await api("POST", `/api/accounts/${account.value}/import`, { csv: await readCsv(file.files[0]) });
      result.replaceChildren(
        h("p", {}, `Imported ${data.imported} ${data.imported === 1 ? "balance" : "balances"}.`),
        h("ul", {}, data.errors.map((e) => h("li", { class: "warning" }, `Line ${e.line}: ${e.message}`))));
    }, false);
  } }, accountLabel, fileLabel, h("button", { class: "primary" }, "Import"));
  const [confirmLabel, confirmWord] = field("Type RESET to confirm", { autocomplete: "off" });
  return [h("h1", {}, "Settings"),
    card("Your data",
      h("p", {}, "Everything is stored in one file on this computer: in %APPDATA%\\FinanceTracker for the " +
        "Windows app, or the data folder when run from source. Nothing is sent anywhere."),
      h("p", {}, h("a", { href: "/api/backup", download: "finance-backup.db" }, "Back up database")),
      h("p", {}, h("a", { href: "/api/export.csv", download: "finance-export.csv" }, "Export balances as CSV"))),
    await backupsCard(),
    card("Allowances",
      form(() => api("PUT", "/api/settings", { pension_annual_allowance: allowance.value }),
        allowanceLabel, h("button", {}, "Save")),
      h("p", { class: "muted" }, "Check the current figure on GOV.UK. This is not tax advice.")),
    card("Import balances from CSV",
      h("p", { class: "muted" }, "Needs a date column and a balance (or amount) column."),
      accounts.length ? importForm : h("p", {}, h("a", { href: "#/accounts" }, "Add an account first")),
      result),
    card("Recently deleted",
      h("p", { class: "muted" }, "Deleted accounts, pots, goals, holdings, regular payments and notes are kept for 30 days."),
      removed.length ? removed.map((item) => h("div", { class: "row" },
        h("span", {}, `${item.what}: ${item.name}`, " ",
          h("span", { class: "muted" }, `deleted ${fmtDate(item.deleted_at)}`)),
        h("button", { type: "button", "aria-label": `Restore ${item.name}`,
          onclick: () => act(() => api("POST", `/api/${item.kind}/${item.id}/restore`)) }, "Restore")))
        : h("p", {}, "Nothing to restore.")),
    card("Reset", h("p", {}, "Deletes every account, balance, contribution, holding, pot, goal, note, event, scenario and plan, and your income. Back up first."),
      form(async () => {
        await api("POST", "/api/reset", { confirm: confirmWord.value });
        document.getElementById("toasts").replaceChildren();
        location.hash = "#/";
      }, confirmLabel, h("button", { class: "danger" }, "Delete everything")))];
}

/* Undo */

function offerUndo(name, restorePath, message = `Deleted ${name}.`, body = undefined) {
  const toast = h("div", { class: "toast" }, h("span", {}, message),
    h("button", { type: "button", onclick: () => {
      toast.remove();
      act(() => api("POST", restorePath, body));
    } }, "Undo"));
  document.getElementById("toasts").append(toast);
  setTimeout(() => toast.remove(), 8000);
}

/* Monthly check-in */

const signed = (pence) => (pence > 0 ? "+" : pence < 0 ? "−" : "") + fmtGBP(Math.abs(pence));

async function checkinPage() {
  const { rows } = await api("GET", "/api/checkin");
  if (!rows.length) {
    return [h("h1", {}, "Monthly check-in"),
      card("No accounts yet", h("p", {}, h("a", { href: "#/accounts" }, "Add your first account")))];
  }
  const [dateLabel, date] = field("Date", { value: todayText() });
  const total = h("strong", { class: "percent" });
  const totalChange = h("span", {});
  const save = h("button", { class: "primary" }, "Save all");
  const chosenDate = () => { try { return parseDate(date.value); } catch (err) { return null; } };
  // A date older than a row's newest balance only adds history, so it leaves today's figure alone.
  const isOlder = (row) => row.last_date !== null && chosenDate() !== null && chosenDate() < row.last_date;
  const sign = (row) => (row.is_liability ? -1 : 1);

  /** One box to type in: an account's balance, or one holding's price. */
  function entry(attrs) {
    const input = h("input", { autocomplete: "off", inputmode: "decimal", ...attrs });
    const problem = h("span", { class: "warning problem" });
    const box = { input, problem, typed: false };
    input.addEventListener("input", () => {
      box.typed = true;
      input.closest(".checkin-row").classList.remove("invalid");
      input.removeAttribute("aria-invalid");
      problem.textContent = "";
      update();
    });
    return box;
  }

  const items = rows.map((row) => {
    const change = h("span", { class: "change" });
    const heading = h("div", { class: "with-icon" }, typeIcon(row.type), h("strong", {}, row.name),
      h("div", { class: "muted" }, TYPE_NAMES[row.type], " · ", row.last_pence === null ? "No balance yet"
        : `${fmtGBP(row.last_pence)}${row.is_liability ? " owed" : ""} on ${fmtDate(row.last_date)}`));
    if (row.suggested_pence !== null) {
      heading.append(h("div", { class: "muted" }, `≈ ${fmtGBP(row.suggested_pence)}, including ` +
        `${fmtGBP(row.suggested_added_pence)} added since last time`));
    }
    if (!row.has_holdings) {
      const box = entry({ "aria-label": `${row.name} ${row.is_liability ? "amount owed" : "balance"}`,
        value: row.last_pence === null ? "" : (row.last_pence / 100).toFixed(2) });
      return { row, change, boxes: [box], account: box,
        el: h("div", { class: "checkin-row" }, heading, box.input, change, box.problem) };
    }
    const boxes = row.holdings.map((holding) => Object.assign(entry({
      "aria-label": `${row.name}: price of ${holding.name}`,
      value: holding.has_price ? priceText(holding.price_pence) : "" }), { holding }));
    const sum = h("strong", { class: "sum" });
    return { row, change, boxes, sum, el: h("div", { class: "checkin-account" },
      h("div", { class: "checkin-row" }, heading, sum, change),
      boxes.map((box) => h("div", { class: "checkin-row price" },
        h("div", {}, box.holding.name, h("div", { class: "muted" },
          `${unitsText(box.holding.units)} ${box.holding.unit_label}, price per unit (£)`)),
        box.input, h("span", {}), box.problem))) };
  });

  /** What the account will be worth, or null if the boxes cannot say yet. */
  function entered({ account, boxes }) {
    if (account) return account.input.value.trim() ? parsePence(account.input.value) : null;
    let total = null;
    for (const { input, holding } of boxes) {
      const price = input.value.trim() ? parseUnitPrice(input.value)
        : holding.has_price ? holding.price_pence : null;
      if (price !== null) total = (total || 0) + Math.round(holding.units * price);
    }
    return total;
  }

  function update() {
    let now = 0;
    let before = 0;
    for (const item of items) {
      const { row, change, boxes, account, sum } = item;
      const last = row.last_pence || 0;
      const value = entered(item);
      const wrong = boxes.some(({ input }) => input.value.trim()
        && (account ? parsePence : parseUnitPrice)(input.value) === null);
      before += sign(row) * last;
      now += sign(row) * (value === null || isOlder(row) ? last : value);
      if (sum) sum.textContent = fmtGBP(value === null ? last : value);
      change.className = "change";
      change.textContent = wrong ? "Check this amount" : "";
      if (!wrong && value !== null && row.last_pence !== null) {
        const difference = value - row.last_pence;
        change.textContent = difference ? signed(difference) : "No change";
        if (difference) change.classList.add(difference * sign(row) > 0 ? "good" : "bad");
      }
    }
    total.textContent = fmtGBP(now);
    totalChange.textContent = `Change: ${signed(now - before)}`;
  }
  date.addEventListener("input", update);

  const inputs = [date, ...items.flatMap((item) => item.boxes.map((box) => box.input))];
  inputs.forEach((input, i) => input.addEventListener("keydown", (event) => {
    if (event.key !== "Enter") return;
    event.preventDefault();   // Enter moves on; only the button saves
    const next = inputs[i + 1] || save;
    next.focus();
    if (next.select) next.select();
  }));

  async function submit() {
    const day = parseDate(date.value);
    const balances = {};
    const prices = {};
    for (const { row, account, boxes } of items) {
      for (const { input, typed, holding } of boxes) {
        // Untouched figures must not be written into the past.
        if (!input.value.trim() || (!typed && isOlder(row))) continue;
        if (account) balances[row.account_id] = input.value;
        else prices[holding.id] = input.value;
      }
    }
    if (!Object.keys(balances).length && !Object.keys(prices).length) {
      throw new Error("Nothing to save. Enter at least one balance or price.");
    }
    let result;
    try {
      result = await api("POST", "/api/checkin", { date: day, balances, prices });
    } catch (err) {
      const bad = [];
      for (const { row, account, boxes } of items) {
        for (const box of boxes) {
          const message = account ? (err.fields || {})[row.account_id] : (err.priceFields || {})[box.holding.id];
          if (!message) continue;
          box.input.closest(".checkin-row").classList.add("invalid");
          box.input.setAttribute("aria-invalid", "true");
          box.problem.textContent = message;
          bad.push(box);
        }
      }
      if (bad.length) setTimeout(() => bad[0].input.select(), 0);   // typing replaces it
      throw err;
    }
    const change = result.change_pence;
    const moved = change === null ? `is now ${fmtGBP(result.net_pence)}`
      : change ? `${change > 0 ? "up" : "down"} ${fmtGBP(Math.abs(change))}` : "unchanged";
    notice = `Saved ${result.saved} ${result.saved === 1 ? "balance" : "balances"}. Net worth ${moved}.`;
    location.hash = "#/";
  }

  let saving = false;
  const sheet = h("form", { class: "checkin", novalidate: true, onsubmit: (event) => {
    event.preventDefault();
    if (saving) return;
    saving = true;
    act(submit, false).finally(() => { saving = false; });
  } },
    dateLabel,
    h("section", { class: "card" }, items.map((item) => item.el)),
    h("div", { class: "checkin-footer" },
      h("span", {}, "Net worth ", total), totalChange, save));
  update();
  return [h("h1", {}, "Monthly check-in"), sheet];
}

/* Router */

const ROUTES = [
  [/^#\/checkin$/, checkinPage],
  [/^#\/$/, dashboard],
  [/^#\/income$/, incomePage],
  [/^#\/portfolio$/, portfolioPage],
  [/^#\/retirement$/, retirementPage],
  [/^#\/scenarios(?:\/(\d+))?$/, scenariosPage],
  [/^#\/events$/, eventsPage],
  [/^#\/spending$/, spendingPage],
  [/^#\/allocation$/, allocationPage],
  [/^#\/accounts$/, accountsPage],
  [/^#\/accounts\/(\d+)$/, accountPage],
  [/^#\/isa$/, isaPage],
  [/^#\/pots$/, potsPage],
  [/^#\/reports$/, reportsPage],
  [/^#\/settings$/, settingsPage],
];

/** Pages that share one place in the menu, with a second row of links between them. */
const SECTIONS = {
  money: [["#/income", "Income"], ["#/spending", "Spending"]],
  plan: [["#/portfolio", "Portfolio"], ["#/retirement", "Retirement"], ["#/scenarios", "Scenarios"], ["#/events", "Events"]],
  savings: [["#/pots", "Pots"], ["#/isa", "ISA"], ["#/allocation", "Allocation"]],
};

function showMenu(hash) {
  const isHere = (target) => (target === "#/" ? hash === "#/" : hash.startsWith(target));
  const mark = (link, here) => {
    if (here) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  };
  const [section, pages] = Object.entries(SECTIONS).find(([, list]) => list.some(([target]) => isHere(target))) || [null, []];
  for (const link of document.querySelectorAll("#menu > a")) {
    mark(link, link.dataset.section ? link.dataset.section === section : isHere(link.getAttribute("href")));
  }
  const row = document.getElementById("subnav");
  row.hidden = !section;
  if (section) document.querySelector(`#menu > a[data-section="${section}"]`).after(row);
  row.replaceChildren(...pages.map(([target, text]) => {
    const link = h("a", { href: target }, text);
    mark(link, isHere(target));
    return link;
  }));
}

async function render() {
  const ticket = ++renderCount;
  const hash = location.hash || "#/";
  showMenu(hash);
  const found = ROUTES.map(([pattern, page]) => [pattern.exec(hash), page]).find(([match]) => match);
  pending = [];
  let content;
  let sample = false;
  try {
    sample = (await api("GET", "/api/settings")).sample_mode;
    content = found ? await found[1](...found[0].slice(1)) : [h("p", {}, "Page not found.")];
  } catch (err) {
    if (ticket === renderCount) { view.replaceChildren(); showError(err); }
    return;
  }
  if (ticket !== renderCount) return;   // the user has already moved on
  charts.forEach(({ chart }) => chart.destroy());
  charts = [];
  showSampleBanner(sample);
  view.replaceChildren(...content.flat(Infinity).filter(Boolean));
  pending.splice(0).forEach((draw) => draw());
}

Chart.defaults.font.family = '"Segoe UI", system-ui, sans-serif';
Chart.defaults.font.size = 13;

const themeButton = document.getElementById("theme");

function applyTheme(theme) {
  document.documentElement.dataset.theme = theme;
  themeButton.textContent = theme === "dark" ? "Light theme" : "Dark theme";
  charts.forEach(({ chart, series, repaint }) => {
    if (repaint) repaint();
    else paint(chart, series);
    chart.update();
  });
}

themeButton.addEventListener("click", () => act(async () => {
  const theme = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  await api("PUT", "/api/settings", { theme });   // stored by the server, so the app remembers it
  applyTheme(theme);
}, false));

window.addEventListener("hashchange", () => { banner.hidden = true; added = ""; render(); });

async function start() {
  try {
    applyTheme((await api("GET", "/api/settings")).theme);
  } catch (err) {
    applyTheme("dark");
  }
  await render();
}
start();
