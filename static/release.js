"use strict";

/* Backups, sample data and reports. Uses app.js, which loads after this. */

/* Sample data */

function welcomeCard() {
  return card("Welcome",
    h("p", {}, "Track your accounts, pensions, debts and goals. Everything stays on this computer."),
    h("div", { class: "toolbar start" },
      h("a", { class: "button", href: "#/accounts" }, "Add your first account"),
      h("button", { type: "button", onclick: () => act(() => api("POST", "/api/sample/load")) },
        "Try with sample data")),
    h("p", { class: "muted" }, "The sample is made up. Exit it at any time to start with your own."));
}

function showSampleBanner(active) {
  const box = document.getElementById("sample");
  box.hidden = !active;
  if (!active) return box.replaceChildren();
  box.replaceChildren(
    h("span", {}, "You're looking at sample data. Exit sample mode to start with your own."),
    h("button", { type: "button", onclick: () => {
      if (!window.confirm("Remove the sample data, including anything you added while looking at it?")) return;
      act(async () => {
        await api("POST", "/api/sample/exit");
        document.getElementById("toasts").replaceChildren();
        if (location.hash !== "#/" && location.hash) location.hash = "#/";
      });
    } }, "Exit sample mode"));
}

/* Backups */

const BACKUP_KINDS = { auto: "Automatic", manual: "Made by you", "pre-restore": "Before a restore" };
const backupKind = (label) => BACKUP_KINDS[label] || (label.startsWith("pre-upgrade") ? "Before an update" : label);
const fileSize = (bytes) => bytes >= 1048576 ? `${(bytes / 1048576).toFixed(1)} MB`
  : `${Math.max(1, Math.round(bytes / 1024))} KB`;
const backupWhen = (created) => `${fmtDate(created.slice(0, 10))} ${created.slice(11, 16)}`;

async function restoreFrom(file) {
  const response = await fetch("/api/restore", { method: "POST",
    headers: { "Content-Type": "application/octet-stream" }, body: file });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || "Could not restore that file");
  location.hash = "#/";
  location.reload();   // every screen, and the theme, from the restored data
}

async function backupsCard() {
  const [{ app_version }, { warning }, { backups, second_folder: second }] = await Promise.all([
    api("GET", "/api/version"), api("GET", "/api/status"), api("GET", "/api/backups")]);
  const picker = h("input", { type: "file", accept: ".db", hidden: true, "aria-label": "Backup file to restore" });
  picker.addEventListener("change", () => {
    const file = picker.files[0];
    picker.value = "";   // so choosing the same file again still counts
    if (!file || !window.confirm(`Replace your current data with ${file.name}? A copy of the current data is kept.`)) {
      return;
    }
    act(() => restoreFrom(file), false);
  });
  const [folderLabel, folder] = field("Second folder", { value: second || "", placeholder: "e.g. E:\\Backups",
    autocomplete: "off", size: 34 });
  // The page redraws after saving, so what happened to the copy is said as an error only if it failed.
  const checkCopy = (result) => {
    if (result.second_copy === "failed") {
      throw new Error("The backup could not be copied to your second folder. Check it is connected.");
    }
  };
  return card("Backups",
    h("p", { class: "muted" }, `Finance Tracker ${app_version}`),
    warning && h("p", { class: "warning", role: "alert" }, `⚠ ${warning}`),
    h("p", {}, "A backup is made once a week when the app starts, and before an update or a restore. " +
      "They are kept on this computer, not encrypted."),
    h("div", { class: "toolbar start" },
      h("button", { type: "button", class: "primary", onclick: () => act(async () => {
        const made = await api("POST", "/api/backups");
        await render();
        checkCopy(made);
      }, false) }, "Back up now"),
      h("button", { type: "button", onclick: () => picker.click() }, "Restore from a file…"), picker),
    backups.length ? h("div", { class: "scroll" }, h("table", {},
      h("tr", {}, ["Made", "Kind", "Size", ""].map((t) => h("th", {}, t))),
      backups.map((b) => h("tr", {},
        h("td", {}, backupWhen(b.created)), h("td", {}, backupKind(b.label)), h("td", {}, fileSize(b.size_bytes)),
        h("td", {}, h("a", { href: `/api/backups/${b.name}`, download: b.name }, "Download"))))))
      : h("p", { class: "muted" }, "No backups yet."),
    h("h3", {}, "Keep a second copy"),
    h("p", { class: "muted" }, "Your backups are on the same disk as your data. Choose a folder on another disk or a USB " +
      "drive, and each weekly backup and each one you make is copied there too. If the drive is not connected, the app " +
      "tries again the next time it starts. The copies are not encrypted, so think before using a shared or online folder."),
    form(async () => {
      const saved = await api("PUT", "/api/backups/folder", { folder: folder.value });
      checkCopy(saved);
    }, folderLabel, h("button", {}, second && "Save folder" || "Use this folder"),
      second && h("button", { type: "button", onclick: () => act(() =>
        api("PUT", "/api/backups/folder", { folder: "" })) }, "Stop copying")),
    second && h("p", {}, "Copied into “Finance Tracker backups” inside ", h("strong", { class: "path" }, second), "."));
}

/* Reports */

const REPORT_PRESETS = [["last_month", "Last month"], ["last_12_months", "Last 12 months"],
  ["tax_year", "This tax year"], ["all_time", "All time"]];
let reportChoice = { preset: "last_12_months" };

function reportSummary(data) {
  const figure = (title, pence, note) => card(title,
    bigMoney(pence), note && h("p", { class: "muted" }, note));
  const percent = data.change_percent === null ? "" : ` (${data.change_percent > 0 ? "+" : ""}${data.change_percent}%)`;
  const table = (title, headings, rows) => rows.length > 0 && card(title, h("div", { class: "scroll" },
    h("table", {}, h("tr", {}, headings.map((t, i) => h("th", { class: i ? "money" : "" }, t))),
      rows.map((cells) => h("tr", {}, cells.map((cell, i) => h("td", { class: i ? "money" : "" }, cell)))))));
  return [
    h("p", {}, `${fmtDate(data.start)} to ${fmtDate(data.end)}`),
    data.starts_empty && h("p", { class: "warning" }, "There were no balances yet on the start date, so the " +
      "change counts from £0. Choose All time to start from your first balance."),
    h("div", { class: "pair" },
      figure("Net worth at the end", data.net_end_pence, `Started at ${fmtGBP(data.net_start_pence)}`),
      figure("Change", data.change_pence, percent.trim()),
      figure("Debts paid down", data.debt_reduced_pence, "Negative means they grew"),
      figure("Price changes", data.investment_gain_pence, "On holdings you have now")),
    table("By type", ["Type", "Start", "End", "Change"], data.by_type.map((r) =>
      [TYPE_NAMES[r.type] + (DEBT_TYPES.includes(r.type) ? " (owed)" : ""),
        fmtGBP(r.start_pence), fmtGBP(r.end_pence), signed(r.change_pence)])),
    table("Biggest movers", ["Account", "Effect on net worth"],
      data.biggest_movers.map((m) => [m.name, signed(m.change_pence)])),
    card(`ISA allowance ${data.isa.tax_year}`,
      h("p", {}, `${fmtGBP(data.isa.used_pence)} used, ${fmtGBP(data.isa.remaining_pence)} remaining.`)),
    table("Goals today", ["Goal", "Amount", "By", "On track"], data.goals.map((g) =>
      [g.name, fmtGBP(g.amount_pence), fmtDate(g.target_date), g.on_track ? "Yes" : "Not yet"])),
  ];
}

async function reportsPage() {
  const query = new URLSearchParams(reportChoice).toString();
  let data = null;
  let problem = null;
  try {
    data = await api("GET", `/api/report?${query}`);
  } catch (err) {
    problem = err.message;   // the controls stay, so the dates can be corrected
  }
  const [fromLabel, from] = field("From", { placeholder: "DD/MM/YYYY", value: data ? fmtDate(data.start) : "" });
  const [toLabel, to] = field("To", { placeholder: "DD/MM/YYYY", value: data ? fmtDate(data.end) : todayText() });
  return [h("h1", {}, "Reports"),
    card("Period",
      h("div", { class: "chips" }, REPORT_PRESETS.map(([preset, text]) => h("button", { type: "button", class: "chip",
        "aria-pressed": String(reportChoice.preset === preset),
        onclick: () => act(() => { reportChoice = { preset }; }) }, text))),
      form(() => { reportChoice = { from: parseDate(from.value), to: parseDate(to.value) }; },
        fromLabel, toLabel, h("button", {}, "Show these dates")),
      problem ? h("p", { class: "warning", role: "alert" }, problem)
        : h("p", {}, h("button", { type: "button", class: "primary",
          onclick: () => act(() => api("POST", "/api/open-in-browser", { path: `/report?${query}` }), false),
        }, "Open printable report"),
        h("span", { class: "muted" }, " Opens in your browser, where you can print or save as PDF."))),
    data && reportSummary(data)];
}
