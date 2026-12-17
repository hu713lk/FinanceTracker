"use strict";

const TYPE_NAMES = {
  current_savings: "Current and savings", cash_isa: "Cash ISA",
  stocks_isa: "Stocks and shares ISA", lifetime_isa: "Lifetime ISA", pension: "Pension",
  stock_plan: "Stock plan", other_holding: "Other holding", credit_card: "Credit card",
};

const view = document.getElementById("view");
const banner = document.getElementById("error");
let charts = [];
let pending = [];      // work that needs the new page to be on screen
let renderCount = 0;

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
  if (!response.ok) throw new Error(data.error || "Something went wrong");
  return data;
}

const gbp = new Intl.NumberFormat("en-GB", { style: "currency", currency: "GBP" });
const fmtGBP = (pence) => gbp.format(pence / 100);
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

/** A chart over {x, y} points with y in pence. */
function lineChart(label, series, formatX) {
  const canvas = h("canvas", { role: "img", "aria-label": label });
  const handle = { chart: null };
  // Without a minimum width a single point gets an axis spanning years.
  const xs = series.flatMap((s) => s.data.map((p) => p.x));
  const low = Math.min(...xs), high = Math.max(...xs);
  const pad = Math.max(0, (6 - (high - low)) / 2);
  pending.push(() => {
    const axis = { grid: { color: colour("--line") }, ticks: { color: colour("--muted") } };
    handle.chart = new Chart(canvas, {
      type: "line",
      data: {
        datasets: series.map((s) => ({
          label: s.label, data: s.data, borderColor: colour(s.colour),
          backgroundColor: colour(s.colour), borderWidth: 2,
          pointRadius: s.data.length > 30 ? 0 : 4,
        })),
      },
      options: {
        responsive: true, maintainAspectRatio: false, animation: false,
        interaction: { mode: "index", intersect: false },
        plugins: {
          legend: { display: series.length > 1, labels: { color: colour("--text") } },
          tooltip: { callbacks: {
            title: (items) => formatX(items[0].parsed.x),
            label: (item) => `${item.dataset.label}: ${fmtGBP(item.parsed.y)}`,
          } },
        },
        scales: {
          x: { ...axis, type: "linear", min: low - pad, max: high + pad,
               ticks: { ...axis.ticks, maxTicksLimit: 6, precision: 0, includeBounds: false,
                        callback: (v) => formatX(v) } },
          y: { ...axis, ticks: { ...axis.ticks, callback: (v) => gbp.format(v / 100).replace(/\.00$/, "") } },
        },
      },
    });
    charts.push(handle.chart);
  });
  return [h("div", { class: "chart" }, canvas), handle];
}

const DAY = 86400000;
const datePoint = (iso, pence) => ({ x: Date.parse(iso) / DAY, y: pence });
const dayLabel = (x) => fmtDate(new Date(Math.round(x) * DAY).toISOString().slice(0, 10));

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

async function dashboard() {
  const [data, { accounts }] = await Promise.all([
    api("GET", "/api/networth"), api("GET", "/api/accounts")]);
  const tile = (title, pence, note) => card(title,
    h("p", { class: "figure" }, fmtGBP(pence)), note && h("p", { class: "muted" }, note));
  const tiles = h("div", { class: "tiles" },
    tile("Net worth", data.net_pence, changeSinceLastMonth(data)),
    tile("Assets", data.assets_pence),
    tile("Credit cards owed", data.liabilities_pence));
  if (!accounts.length) {
    return [h("h1", {}, "Dashboard"), tiles,
      card("Nothing here yet", h("p", {}, h("a", { href: "#/accounts" }, "Add your first account")))];
  }
  const history = data.history.length
    ? lineChart("Net worth over time", [{ label: "Net worth", colour: "--series-1",
        data: data.history.map((p) => datePoint(p.date, p.net_pence)) }], dayLabel)[0]
    : h("p", { class: "muted" }, "Enter a balance to start the chart.");
  const total = Math.max(1, data.assets_pence);
  const breakdown = h("table", {}, Object.entries(TYPE_NAMES)
    .filter(([type]) => type in data.by_type)
    .map(([type, name]) => {
      const pence = data.by_type[type];
      const owed = type === "credit_card";
      return h("tr", {},
        h("td", {}, name, !owed && h("div", { class: "bar" },
          h("div", { style: `width:${Math.max(0, pence / total * 100)}%` }))),
        h("td", { class: "money" }, fmtGBP(owed ? -pence : pence)));
    }));
  return [h("h1", {}, "Dashboard"), tiles, card("Net worth over time", history), card("By type", breakdown)];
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
      h("button", { type: "button", class: "danger", onclick: () => {
        if (confirm(`Delete "${account.name}" and all its history?`)) {
          act(() => api("DELETE", `/api/accounts/${account.id}`));
        }
      } }, "Delete account"));
  };
  return h("div", {},
    h("div", { class: "row" },
      h("span", {}, h("a", { href: `#/accounts/${account.id}` }, account.name), " ",
        h("span", { class: "muted" }, account.provider)),
      h("span", {}, h("strong", {}, fmtGBP(account.current_pence)), account.is_liability ? " owed " : " ",
        h("button", { type: "button", onclick: toggle("balance", balanceForm) }, "Update balance"), " ",
        h("button", { type: "button", onclick: toggle("edit", editForm) }, "Edit"))),
    extra);
}

async function accountsPage() {
  const { accounts } = await api("GET", "/api/accounts");
  const groups = typeOptions.map(([type, name]) => {
    const rows = accounts.filter((a) => a.type === type);
    return rows.length ? card(name, rows.map(accountRow)) : null;
  });
  const [nameLabel, name] = field("Name", { required: true });
  const [typeLabel, type] = select("Type", typeOptions);
  const [providerLabel, provider] = field("Provider (optional)", {});
  return [h("h1", {}, "Accounts"),
    accounts.length ? groups : h("p", { class: "muted" }, "No accounts yet. Add one below."),
    card("Add account", form(() => api("POST", "/api/accounts",
      { name: name.value, type: type.value, provider: provider.value }),
      nameLabel, typeLabel, providerLabel, h("button", { class: "primary" }, "Add account")))];
}

/* Router */

const ROUTES = [
  [/^#\/$/, dashboard],
  [/^#\/accounts$/, accountsPage],
];

async function render() {
  const ticket = ++renderCount;
  const hash = location.hash || "#/";
  for (const link of document.querySelectorAll("nav a")) {
    const target = link.getAttribute("href");
    const here = target === "#/" ? hash === "#/" : hash.startsWith(target);
    if (here) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  const found = ROUTES.map(([pattern, page]) => [pattern.exec(hash), page]).find(([match]) => match);
  pending = [];
  let content;
  try {
    content = found ? await found[1](...found[0].slice(1)) : [h("p", {}, "Page not found.")];
  } catch (err) {
    if (ticket === renderCount) { view.replaceChildren(); showError(err); }
    return;
  }
  if (ticket !== renderCount) return;   // the user has already moved on
  charts.forEach((chart) => chart.destroy());
  charts = [];
  view.replaceChildren(...content.flat(Infinity).filter(Boolean));
  pending.splice(0).forEach((draw) => draw());
}

window.addEventListener("hashchange", () => { banner.hidden = true; render(); });
render();
