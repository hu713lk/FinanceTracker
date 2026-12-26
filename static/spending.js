"use strict";

/* Monthly spending from bank statements. Uses the helpers in app.js, which loads after this file. */

// Held here only while the app is open, so a category can be changed without choosing the files again.
let statements = null;

function spendingResult(data, income) {
  const total = data.monthly_pence;
  const use = income.configured
    ? h("button", { type: "button", class: "primary", onclick: () => act(async () => {
      await api("PUT", "/api/income/spending", { spending: (total / 100).toFixed(2) });
      location.hash = "#/income";
    }, false) }, "Use as my monthly spending")
    : h("p", {}, h("a", { href: "#/income" }, "Add your income"), " to use this figure in your projections.");
  return [
    card("Your average month",
      h("p", { class: "figure" }, fmtGBP(total)),
      h("p", { class: "muted" }, `From ${data.transactions} transactions between ${fmtDate(data.first)} and ` +
        `${fmtDate(data.last)}, about ${plural(data.months, "month")}.`),
      data.unread > 0 && h("p", { class: "warning" }, `⚠ ${plural(data.unread, "row")} could not be read and ` +
        `${data.unread === 1 ? "is" : "are"} not included.`),
      h("table", {}, data.by_category.map((c) => h("tr", {},
        h("td", { class: c.category === "Not spending" ? "muted" : "" }, c.category === "Not spending"
          ? "Not spending (left out of the total)" : c.category),
        h("td", { class: "money" }, fmtGBP(c.monthly_pence))))),
      income.configured && h("p", {}, `Your Income page uses ${fmtGBP(income.plan.spending_monthly_pence)} a month now.`),
      use),
    card("Check the categories",
      h("p", { class: "muted" }, "These are guesses. Your changes are remembered for next time. Set transfers, savings and " +
        "payments on debts you track here to “Not spending”, so they are not counted twice."),
      h("div", { class: "scroll" }, h("table", {},
        h("tr", {}, h("th", {}, "Paid to"), h("th", {}, "Times"), h("th", { class: "money" }, "Total"), h("th", {}, "Category")),
        data.payees.map((p) => {
          const choice = h("select", { "aria-label": `Category for ${p.name}` },
            data.categories.map((c) => h("option", { value: c }, c)));
          choice.value = p.category;
          choice.addEventListener("change", () => act(() =>
            api("PUT", "/api/spending/rule", { name: p.name, category: choice.value })));
          return h("tr", {}, h("td", {}, p.name), h("td", {}, String(p.times)),
            h("td", { class: "money" }, fmtGBP(p.total_pence)), h("td", {}, choice));
        }))),
      data.more_payees > 0 && h("p", { class: "muted" }, `And ${data.more_payees} smaller ones, counted in the totals above.`))];
}

async function spendingPage() {
  const income = await api("GET", "/api/income");
  let data = null;
  let problem = null;
  if (statements) {
    try {
      data = await api("POST", "/api/spending", statements);
    } catch (err) {
      problem = err.message;   // the form stays, so other files can be chosen
    }
  }
  const [fileLabel, file] = field("Statements (CSV files)", { type: "file", accept: ".csv,text/csv", multiple: true,
    required: true });
  const [signLabel, sign] = select("In the file, money you spend is", [["auto", "Work it out"],
    ["negative", "Negative, such as -12.50"], ["positive", "Positive, such as 12.50"]], statements ? statements.sign : "auto");
  return [h("h1", {}, "Spending"),
    h("p", { class: "muted" }, "Work out what you really spend each month. The transactions stay on this computer and are not saved."),
    card("Choose your statements",
      form(async () => {
        statements = { files: await Promise.all([...file.files].map(readCsv)), sign: sign.value };
      }, fileLabel, signLabel, h("button", { class: "primary" }, "Work out my spending")),
      problem && h("p", { class: "warning", role: "alert" }, `⚠ ${problem}`),
      h("p", { class: "muted" }, "Download them from your bank's website as CSV. Three months or more gives a fairer average. " +
        "Add your credit card's statements too, and leave the payments to the card as “Not spending”.")),
    data && spendingResult(data, income)];
}
