"use strict";

/* Saved scenarios beside the current plan. Uses planning.js and app.js. */

const wholePounds = (pence) => fmtGBP(Math.round(pence / 100) * 100).replace(/\.00$/, "");

/** What a scenario changes, in words. */
function scenarioChanges(s) {
  return [
    s.retire_age !== null && `Retire at ${s.retire_age}`,
    s.annual_spending_pence !== null && `Spend ${wholePounds(s.annual_spending_pence)} a year in retirement`,
    s.overpaying && `Overpay ${s.account_name} by ${wholePounds(s.extra_monthly_pence)} a month` +
      (s.then_account_name ? `, then save into ${s.then_account_name}` : ""),
    s.extra_monthly_pence > 0 && !s.overpaying && `Save ${wholePounds(s.extra_monthly_pence)} more a month` +
      (s.account_name ? ` into ${s.account_name}` : ""),
    s.rate_shift !== 0 && `Growth ${Math.abs(s.rate_shift)} points ${s.rate_shift > 0 ? "higher" : "lower"}`,
  ].filter(Boolean);
}

function scenarioForm(data, editing) {
  const saved = editing || { name: "", retire_age: null, annual_spending_pence: null, extra_monthly_pence: 0,
    account_id: null, rate_shift: 0, then_account_id: null };
  const { current } = data;
  const [nameLabel, name] = field("Name", { required: true, maxlength: 100, value: saved.name,
    placeholder: "e.g. Retire at 60" });
  const [ageLabel, age] = field("Retire at age", { type: "number", min: 40, max: 80,
    value: saved.retire_age, placeholder: `${current.retire_age} in your plan` });
  const [spendLabel, spend] = field("Spending a year in retirement, after tax (£)", { inputmode: "decimal",
    value: saved.annual_spending_pence === null ? "" : priceText(saved.annual_spending_pence),
    placeholder: `${wholePounds(current.annual_spending_pence)} in your plan` });
  const [extraLabel, extra] = field("Extra saved or overpaid each month until then (£)", { inputmode: "decimal",
    value: saved.extra_monthly_pence ? priceText(saved.extra_monthly_pence) : "" });
  const places = [...data.accounts.map((a) => [a.id, a.name]), ...data.debts.map((a) => [a.id, `${a.name} (overpay)`])];
  const known = (list, id) => (list.some(([value]) => value === id) ? id : null);
  const [intoLabel, into] = select("Extra goes into", places, known(places, saved.account_id));
  const savers = data.accounts.map((a) => [a.id, a.name]);
  const [thenLabel, then] = select("Once it is paid off, save into", savers, known(savers, saved.then_account_id));
  const showThen = () => { thenLabel.hidden = !data.debts.some((a) => a.id === Number(into.value)); };
  into.addEventListener("change", showThen);
  showThen();
  const [shiftLabel, shift] = field("Growth a year, higher or lower (points)", { type: "number", min: -10, max: 10,
    step: "any", value: saved.rate_shift || "", placeholder: "e.g. -1" });
  const save = async () => {
    await api(editing ? "PUT" : "POST", editing ? `/api/scenarios/${editing.id}` : "/api/scenarios", {
      name: name.value, retire_age: age.value.trim() ? Number(age.value) : null, spending: spend.value,
      extra_monthly: extra.value, account_id: into.value,
      then_account_id: thenLabel.hidden ? "" : then.value, rate_shift: shift.value.trim() ? Number(shift.value) : 0 });
    if (editing) location.hash = "#/scenarios";
  };
  return card(editing ? `Change "${editing.name}"` : "Add a scenario",
    h("p", { class: "muted" }, "Fill in only what is different. Anything left empty stays the same as your plan."),
    form(save, nameLabel, ageLabel, spendLabel, extraLabel, places.length > 0 && intoLabel, thenLabel, shiftLabel,
      h("button", { class: "primary" }, editing ? "Save changes" : "Add scenario"),
      editing && h("a", { class: "button", href: "#/scenarios" }, "Cancel")),
    h("p", { class: "muted" }, "Extra saving is on top of what you save now, including anything the Income page adds, " +
      "so it means spending that much less. " +
      "To compare overpaying a debt with investing, add one scenario for each with the same amount. When an overpaid debt " +
      "clears early, both the extra and the normal payment are saved until it would have cleared anyway."));
}

function scenarioTable(data, columns) {
  const versus = (pence, base) => {
    const difference = Math.round(pence / 100) - Math.round(base / 100);
    return h("div", { class: "muted" }, difference === 0 ? "Same as your plan"
      : `${wholePounds(Math.abs(difference) * 100)} ${difference > 0 ? "more" : "less"}`);
  };
  const cells = (show) => columns.map(({ outcome, settings }) =>
    h("td", {}, outcome ? show(outcome, settings) : "–"));
  const row = (title, show) => h("tr", {}, h("th", { scope: "row" }, title), cells(show));
  return h("div", { class: "scroll" }, h("table", { class: "compare" },
    h("tr", {}, h("td", {}), columns.map(({ name }) => h("th", { scope: "col" }, name))),
    h("tr", {}, h("th", { scope: "row" }, "What changes"), columns.map(({ settings, problem }) => h("td", {},
      settings ? scenarioChanges(settings).map((text) => h("div", {}, text)) : "–",
      problem && h("div", { class: "bad" }, `⚠ ${problem}`)))),
    row("Retire", (o) => (o.months_to_retirement
      ? `At ${o.retire_age}, in ${monthYear(addMonths(new Date(), o.months_to_retirement))}` : "Now")),
    row("Savings when you retire", (o) => wholePounds(o.pot_at_retirement_today_pence)),
    columns.some(({ outcome }) => outcome && outcome.owed_today_pence > 0) && [
      row("Still owed when you retire", (o) => wholePounds(o.owed_today_pence)),
      row("Savings less debts then", (o, settings) => [
        wholePounds(o.pot_at_retirement_today_pence - o.owed_today_pence),
        settings && o.retire_age === data.current.retire_age && versus(o.pot_at_retirement_today_pence - o.owed_today_pence,
          data.current.pot_at_retirement_today_pence - data.current.owed_today_pence)])],
    row("How long it lasts", (o) => [
      h("strong", { class: o.lasts_to_plan_age ? "good" : "bad" }, outlookVerdict(o, data.plan_to_age)),
      o.gap_from_age !== null && h("div", { class: "muted" },
        `Short from age ${Math.floor(o.gap_from_age)} to about ${Math.ceil(o.gap_to_age)}`),
      o.gap_from_age !== null && o.depleted_age !== null && h("div", { class: "muted" },
        `Then lasts to age ${Math.floor(o.depleted_age)}`)]),
    row(`Left at ${data.plan_to_age}`, (o, settings) => [wholePounds(o.left_today_pence),
      settings && versus(o.left_today_pence, data.current.left_today_pence)]),
    row("In poor markets", (o) => h("strong", { class: o.poor.lasts_to_plan_age ? "good" : "bad" },
      outlookVerdict(o.poor, data.plan_to_age))),
    row("Tax in retirement", (o) => wholePounds(o.tax_today_pence)),
    h("tr", {}, h("td", {}), columns.map(({ settings }) => h("td", {}, settings && h("div", { class: "toolbar start" },
      h("a", { href: `#/scenarios/${settings.id}`, "aria-label": `Change ${settings.name}` }, "Change"),
      h("button", { type: "button", class: "danger", "aria-label": `Delete ${settings.name}`,
        onclick: () => act(async () => {
          await api("DELETE", `/api/scenarios/${settings.id}`);
          offerUndo(settings.name, `/api/scenarios/${settings.id}/restore`);
          if (location.hash !== "#/scenarios") location.hash = "#/scenarios";
        }) }, "Delete")))))));
}

async function scenariosPage(id) {
  const data = await api("GET", "/api/scenarios");
  const head = [h("h1", {}, "Scenarios"),
    h("p", { class: "muted" }, "Compare choices with your current plan. A rough model, not financial advice.")];
  if (!data.configured) {
    return [head, card("Save your retirement plan first",
      h("p", {}, "Scenarios are compared with it. ", h("a", { href: "#/retirement" }, "Go to Retirement")))];
  }
  const editing = id && data.scenarios.map((s) => s.settings).find((s) => s.id === Number(id));
  if (id && !editing) {
    return [head, card(null, h("p", {}, "That scenario no longer exists. ",
      h("a", { href: "#/scenarios" }, "Back to scenarios")))];
  }
  if (editing) return [head, scenarioForm(data, editing)];

  const columns = [{ name: "Your plan now", outcome: data.current, settings: null, problem: null },
    ...data.scenarios.map((s) => ({ ...s, name: s.settings.name }))];
  // Each keeps its place's colour, even beside one that cannot be worked out.
  const lines = columns.map(({ name, outcome }, i) => outcome && { label: name, colour: `--series-${i + 1}`, dash: i > 0,
    data: outcome.points.map((p) => ({ x: p.age, y: p.balance_today_pence })) }).filter(Boolean);
  const [chart] = lineChart("Savings in today's money by age, for each scenario", lines,
    (age) => `Age ${Math.round(age)}`, "nearest");
  return [head,
    card("Side by side", h("p", { class: "muted" }, "Everything is in today's money. Savings leave out property and debts."),
      chart, scenarioTable(data, columns)),
    data.scenarios.length < data.most ? scenarioForm(data, null)
      : card(null, h("p", { class: "muted" }, `That is all ${data.most}. Delete one to add another.`)),
    card("Good to know", h("ul", {}, [
      "Scenarios are saved, and follow your balances, income and plan as those change.",
      "They change nothing on the other pages.",
      "Poor markets means investments and pensions growing 2 points a year less, with a 30% fall as you retire.",
      "Payments on a debt you still owe when you retire are not taken from your savings. Add them to your spending.",
      "Everything the Retirement page leaves out is left out here too.",
    ].map((text) => h("li", {}, text))))];
}
