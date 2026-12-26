"use strict";

/* Pensions, regular payments, notes, retirement and allocation. Uses app.js, which loads after this. */

const STATE_PENSION_URL = "https://www.gov.uk/check-state-pension";

const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

/* Pension panel */

async function pensionCard(account) {
  const [terms, year] = await Promise.all([
    api("GET", `/api/accounts/${account.id}/pension`), api("GET", "/api/pension")]);
  const [employerLabel, employer] = field("Employer pays in each month (£)", { inputmode: "decimal",
    value: priceText(terms.employer_monthly_pence) });
  const [dateLabel, date] = field("Date paid", { value: todayText(), required: true });
  const [amountLabel, amount] = field("Contribution (£)", { inputmode: "decimal", required: true });
  const [sourceLabel, source] = select("Paid by", [["employee", "You"], ["employer", "Your employer"]]);
  const percent = year.allowance_pence ? year.used_pence / year.allowance_pence * 100 : year.used_pence ? 100 : 0;
  return card("Pension allowance",
    h("p", { class: "muted" }, "This is not tax advice. The tapered allowance and carry-forward are ignored."),
    h("div", { class: year.over_allowance ? "ring-row over" : "ring-row" },
      graphic(ring(percent, `${Math.round(percent)}% of the annual allowance used`)),
      h("div", {},
        h("strong", {}, `${fmtGBP(year.used_pence)} used, ${fmtGBP(year.remaining_pence)} remaining`),
        h("div", { class: "muted" }, `Tax year ${year.tax_year}, all your pensions together. You ` +
          `${fmtGBP(year.employee_pence)}, employer ${fmtGBP(year.employer_pence)}. `,
          h("a", { href: "#/settings" }, `Allowance ${fmtGBP(year.allowance_pence)}`)))),
    year.over_allowance && h("p", { class: "warning" },
      `⚠ Over the annual allowance by ${fmtGBP(year.used_pence - year.allowance_pence)}.`),
    h("h3", {}, "Add contribution"),
    form(() => api("POST", `/api/accounts/${account.id}/pension-contributions`,
      { date: parseDate(date.value), amount: amount.value, source: source.value }),
      dateLabel, amountLabel, sourceLabel, h("button", { class: "primary" }, "Add contribution")),
    h("p", { class: "muted" }, "To correct a mistake, add the same amount with a minus sign."),
    h("h3", {}, "Employer contribution"),
    form(() => api("PUT", `/api/accounts/${account.id}/pension`, { employer_monthly: employer.value }),
      employerLabel, h("button", {}, "Save")),
    h("p", { class: "muted" }, "Used in projections, unless the Income page covers this pension. It does not record contributions; " +
      "add an employer regular payment below for that."));
}

/* Regular payments */

async function recurringCard(account) {
  const { rules } = await api("GET", `/api/recurring?account_id=${account.id}`);
  const isPension = account.type === "pension";
  const recorded = isPension || ["cash_isa", "stocks_isa", "lifetime_isa"].includes(account.type);
  const [amountLabel, amount] = field("Amount each month (£)", { inputmode: "decimal", required: true });
  const [dayLabel_, day] = field("Day of month", { type: "number", min: 1, max: 31, value: 1, required: true });
  const [startLabel, start] = field("Start date", { value: todayText(), required: true });
  const [endLabel, end] = field("End date (optional)", { placeholder: "DD/MM/YYYY" });
  const [sourceLabel, source] = isPension
    ? select("Paid by", [["employee", "You"], ["employer", "Your employer"]]) : [null, null];
  return card("Regular payments",
    rules.length ? rules.map((rule) => h("div", { class: "row" },
      h("span", {}, h("strong", {}, fmtGBP(rule.monthly_pence)), ` on day ${rule.day_of_month}, from ` +
        `${fmtDate(rule.start_date)}${rule.end_date ? ` to ${fmtDate(rule.end_date)}` : ""}` +
        (rule.source === "employer" ? ", paid by your employer" : "")),
      h("button", { type: "button", class: "danger", "aria-label": "Delete regular payment",
        onclick: () => act(async () => {
          await api("DELETE", `/api/recurring/${rule.id}`);
          offerUndo("regular payment", `/api/recurring/${rule.id}/restore`);
        }) }, "Delete")))
      : h("p", { class: "muted" }, "None yet."),
    h("p", { class: "muted" }, recorded
      ? "Each payment due is recorded as a contribution, including past ones back to the start date, " +
        "so do not add those by hand as well. Projections use these amounts."
      : "Projections use these amounts. Balances are not changed."),
    h("p", { class: "muted" }, "Days 29 to 31 are paid on the 28th."),
    form(() => api("POST", "/api/recurring", { account_id: account.id, amount: amount.value,
      day_of_month: Number(day.value), start_date: parseDate(start.value),
      end_date: end.value.trim() ? parseDate(end.value) : null, source: source ? source.value : "employee" }),
      amountLabel, dayLabel_, startLabel, endLabel, sourceLabel,
      h("button", { class: "primary" }, "Add payment")));
}

/* Notes */

async function notesCard(account) {
  const { notes } = await api("GET", `/api/notes?account_id=${account.id}`);
  const [textLabel, text] = field("Note", { required: true, maxlength: 500 });
  const [remindLabel, remind] = field("Remind me on (optional)", { placeholder: "DD/MM/YYYY" });
  const [aboutLabel, about] = field("Or the date it is about", { placeholder: "DD/MM/YYYY" });
  const before = [30, 60, 90].map((days) => h("button", { type: "button", class: "chip", onclick: () => act(() => {
    const [year, month, day] = parseDate(about.value).split("-").map(Number);
    remind.value = fmtDate(localISO(new Date(year, month - 1, day - days)));
  }, false) }, `${days} days before`));
  return card("Notes",
    notes.map((note) => {
      const done = h("input", { type: "checkbox", checked: note.done,
        onchange: () => act(() => api("PUT", `/api/notes/${note.id}`, { done: done.checked })) });
      return h("div", { class: "row" },
        h("label", { class: "check" }, done, h("span", { class: note.done ? "muted done" : "" }, note.text,
          note.remind_on && h("span", { class: "muted" }, ` · reminder ${fmtDate(note.remind_on)}`))),
        h("button", { type: "button", class: "danger", "aria-label": `Delete note ${note.text.slice(0, 40)}`,
          onclick: () => act(async () => {
            await api("DELETE", `/api/notes/${note.id}`);
            offerUndo("note", `/api/notes/${note.id}/restore`);
          }) }, "Delete"));
    }),
    form(() => api("POST", "/api/notes", { account_id: account.id, text: text.value,
      remind_on: remind.value.trim() ? parseDate(remind.value) : null }),
      textLabel, remindLabel, aboutLabel, h("div", { class: "chips" }, before),
      h("button", { class: "primary" }, "Add note")),
    h("p", { class: "muted" }, "For a fixed rate that ends, enter its end date and pick how early to be told."));
}

async function comingUpCard(accounts) {
  const { reminders } = await api("GET", "/api/reminders");
  if (!reminders.length) return null;
  return card("Coming up", reminders.map((item) => {
    const late = item.days_until < 0;
    const when = late ? `⚠ Overdue by ${plural(-item.days_until, "day")}`
      : item.days_until === 0 ? "Today" : `In ${plural(item.days_until, "day")}`;
    const account = accounts.find((a) => a.id === item.account_id);
    return h("div", { class: "row" },
      h("span", {}, h("strong", { class: late ? "bad" : "" }, when), ` · ${item.text} `,
        h("span", { class: "muted" }, fmtDate(item.date)),
        account && h("span", {}, " · ", h("a", { href: `#/accounts/${account.id}` }, account.name))),
      item.kind === "note" ? h("button", { type: "button", "aria-label": `Mark done: ${item.text.slice(0, 40)}`,
        onclick: () => act(() => api("PUT", `/api/notes/${item.note_id}`, { done: true })) }, "Done")
        : h("a", { href: item.kind === "checkin_due" ? "#/checkin" : "#/isa" },
          item.kind === "checkin_due" ? "Check in" : "ISA"));
  }));
}

/* Retirement */

function retirementForm(plan) {
  const value = (pence) => (pence ? priceText(pence) : "");
  const [bornLabel, born] = field("Date of birth", { required: true, placeholder: "DD/MM/YYYY",
    value: plan ? fmtDate(plan.date_of_birth) : "" });
  const number = (label, initial) => field(label, { type: "number", required: true, value: initial });
  const [retireLabel, retire] = number("Retire at age", plan ? plan.retire_age : 67);
  const [spendLabel, spend] = field("Spending a year after tax, in today's money (£)", { inputmode: "decimal",
    required: true, value: value(plan && plan.annual_spending_pence) });
  const [stateLabel, state] = field("State pension a year (£)", { inputmode: "decimal",
    value: value(plan && plan.state_pension_annual_pence) });
  const [ageLabel, stateAge] = number("State pension age", plan ? plan.state_pension_age : 67);
  const [otherLabel, other] = field("Final salary pension a year, before tax (£, optional)", { inputmode: "decimal",
    value: value(plan && plan.other_pension_annual_pence) });
  const [otherAgeLabel, otherAge] = number("Paid from age", plan ? plan.other_pension_age : 65);
  const [toLabel, to] = number("Plan to age", plan ? plan.plan_to_age : 95);
  return card("Your plan",
    form(() => api("PUT", "/api/retirement/settings", {
      date_of_birth: parseDate(born.value), retire_age: Number(retire.value), spending: spend.value,
      state_pension: state.value, state_pension_age: Number(stateAge.value), plan_to_age: Number(to.value),
      other_pension: other.value, other_pension_age: Number(otherAge.value) }),
      bornLabel, retireLabel, spendLabel, stateLabel, ageLabel, otherLabel, otherAgeLabel, toLabel,
      h("button", { class: "primary" }, "Save plan")),
    h("p", { class: "muted" }, "Find your state pension figure on the ",
      h("a", { href: STATE_PENSION_URL, target: "_blank", rel: "noopener noreferrer" },
        "government's state pension forecast"), ". Left empty, it counts as £0. Include any rent, mortgage or loan payments you would still have in your spending."),
    h("p", { class: "muted" }, "A final salary or career average pension pays an income for life. Enter it in today's money. " +
      "Do not add it as an account too. Anything it pays before you retire is left out."));
}

function outlookVerdict(data, planTo) {
  if (data.gap_from_age !== null) return "Not all your money can be reached in time";
  return data.lasts_to_plan_age ? `Lasts past ${planTo}` : `Money lasts to age ${Math.floor(data.depleted_age)}`;
}

const marketNote = (m) => `Poor markets: investments and pensions grow ${m.shift_percent} points a year less, and fall ` +
  `${m.crash_percent}% as you retire. Good markets: they grow ${m.shift_percent} points more. Cash is not affected. These ` +
  "are examples, not the worst or best that could happen.";

async function retirementPage() {
  const data = await api("GET", "/api/retirement");
  const head = [h("h1", {}, "Retirement"),
    h("p", { class: "muted" }, "A rough model, not financial or tax advice. Assumptions, not a forecast.")];
  if (!data.configured) return [head, retirementForm(null)];
  const { plan } = data;
  const points = data.series.map((p) => ({ x: p.age, y: p.balance_today_pence }));
  const lines = [{ label: "Pot in today's money", colour: "--series-1", data: points }];
  if (data.depleted_age !== null) {
    lines.push({ label: `Runs out at ${Math.floor(data.depleted_age)}`, colour: "--series-2",
      data: [{ x: data.depleted_age, y: 0 }] });
  }
  const { poor, good } = data.markets;
  const market = (label, colour, outcome) => ({ label, colour, dash: true, data: outcome.points
    .filter((p) => p.age >= data.series[0].age).map((p) => ({ x: p.age, y: p.balance_today_pence })) });
  lines.push(market("Good markets", "--series-3", good), market("Poor markets", "--series-4", poor));
  const [chart] = lineChart("Pot in today's money by age", lines, (age) => `Age ${Math.round(age)}`, "nearest");
  const wait = data.months_to_retirement;
  const early = data.gap_from_age !== null;
  return [head,
    card("The outlook",
      h("p", { class: "percent goal-percent" }, `Pot at retirement ${fmtGBP(data.pot_at_retirement_pence)} ` +
        `(${fmtGBP(data.pot_at_retirement_today_pence)} in today's money)`),
      h("p", { class: "muted" }, wait ? `Retiring in ${plural(Math.floor(wait / 12), "year")} and ` +
        `${plural(wait % 12, "month")}.` : "Retiring now."),
      h("p", { class: data.lasts_to_plan_age ? "percent good" : "percent bad" }, outlookVerdict(data, plan.plan_to_age)),
      early && h("p", { class: "warning", role: "alert" }, `⚠ From age ${Math.floor(data.gap_from_age)} to about ` +
        `${Math.ceil(data.gap_to_age)}, the money you can use does not cover all your spending. Pensions open at ` +
        `${data.pension_age} and Lifetime ISAs at 60.` + (data.depleted_age === null ? ""
        : ` After that, money lasts to age ${Math.floor(data.depleted_age)}.`)),
      h("p", {}, `Tax over your retirement: about ${fmtGBP(data.tax_today_pence)} in today's money. ` +
        "It is already taken off."),
      data.short_events.map((e) => h("p", { class: "warning" },
        `⚠ “${e.name}” costs ${fmtGBP(e.short_pence)} more than its account would have.`)),
      chart,
      h("h3", {}, "If markets do better or worse"),
      h("table", {}, [["Poor markets", poor], ["Good markets", good]].map(([name, outcome]) => h("tr", {},
        h("th", { scope: "row" }, name),
        h("td", {}, h("strong", { class: outcome.lasts_to_plan_age ? "good" : "bad" },
          outlookVerdict(outcome, plan.plan_to_age)))))),
      h("p", { class: "muted" }, marketNote(data.markets)),
      h("p", {}, `Illustrative income at 4% of the pot: ${fmtGBP(data.sustainable_income_today_pence)} ` +
        "a year in today's money, before tax and any state pension."),
      h("p", {}, h("a", { href: "#/scenarios" }, "Compare with another plan"),
        ", such as retiring earlier or saving more.")),
    retirementForm(plan),
    card("How it is worked out", h("ul", {}, [
      "Savings outside pensions are spent first, then pensions. Another order could mean less tax.",
      `Pension withdrawals are 25% tax-free, up to £268,275 in total. The rest is taxed with your state pension, at ` +
        `${data.region === "scotland" ? "Scottish rates" : "the rates for England, Wales and Northern Ireland"}` +
        " (set where you live on the Income page).",
      `Pensions open at ${data.pension_age} and Lifetime ISAs at 60. Some pension schemes have other ages.`,
      "Tax bands stay put until April 2031, then rise with inflation.",
      "Contributions stop when you retire.",
      "The state pension and any final salary pension are assumed to rise with inflation.",
      "Your events are included, in today's money.",
    ].map((text) => h("li", {}, text)))),
    card("What this leaves out", h("ul", {}, [
      "Tax on savings interest, dividends and selling investments outside an ISA or pension.",
      "The tapered annual allowance and carry-forward.",
      "Property and debts: only cash, investments, pensions and other holdings make the pot.",
      "Markets going up and down from year to year: each line grows at one steady rate, apart from the fall in poor markets.",
    ].map((text) => h("li", {}, text))))];
}

/* Allocation */

const CLASS_NAMES = ["Cash", "Investments", "Pension", "Property", "Gold & other"];
const classColour = (name) => `--series-${CLASS_NAMES.indexOf(name) + 1}`;

function donut(classes) {
  const canvas = h("canvas", { role: "img", "aria-label": "Asset allocation; the figures are listed beside it" });
  pending.push(() => {
    const chart = new Chart(canvas, {
      type: "doughnut",
      data: { labels: classes.map((c) => c.class),
        datasets: [{ data: classes.map((c) => c.pence), borderWidth: 2 }] },
      options: { responsive: true, maintainAspectRatio: false, animation: false, cutout: "60%",
        plugins: { legend: { display: false },
          tooltip: { callbacks: { label: (item) => `${item.label}: ${fmtGBP(item.parsed)}` } } } },
    });
    // Each class keeps its colour whichever others are present.
    const repaint = () => {
      chart.data.datasets[0].backgroundColor = classes.map((c) => colour(classColour(c.class)));
      chart.data.datasets[0].borderColor = colour("--surface");
    };
    repaint();
    chart.update();
    charts.push({ chart, repaint });
  });
  return h("div", { class: "donut" }, canvas);
}

function targetEditor(data) {
  const inputs = CLASS_NAMES.map((name) => field(`${name} (%)`, { type: "number", min: 0, max: 100, step: "any",
    value: data.target && data.target[name] !== undefined ? data.target[name] : "" }));
  return card("Target (optional)",
    data.compare.length > 0 && h("table", {},
      h("tr", {}, ["Class", "Now", "Target", "Difference"].map((t) => h("th", {}, t))),
      data.compare.map((row) => h("tr", {},
        h("td", {}, row.class), h("td", {}, `${row.percent}%`), h("td", {}, `${row.target_percent}%`),
        h("td", {}, row.diff_pence === 0 ? "On target"
          : `${fmtGBP(Math.abs(row.diff_pence))} ${row.diff_pence > 0 ? "over" : "under"}`)))),
    form(() => {
      const target = {};
      inputs.forEach(([, input], i) => { if (input.value.trim()) target[CLASS_NAMES[i]] = Number(input.value); });
      return api("PUT", "/api/allocation/target", { target });
    }, inputs.map(([label]) => label), h("button", { class: "primary" }, "Save target"),
    data.target && h("button", { type: "button",
      onclick: () => act(() => api("PUT", "/api/allocation/target", { target: null })) }, "Remove target")),
    h("p", { class: "muted" }, "Targets must total 100%."));
}

async function allocationPage() {
  const data = await api("GET", "/api/allocation");
  const head = [h("h1", {}, "Allocation"),
    h("p", { class: "muted" }, "What your assets are made of. This is not financial advice.")];
  const debts = data.debt_pence !== 0 && h("p", {}, `Debts and overdrafts, not in the chart: ${fmtGBP(data.debt_pence)}`);
  if (!data.classes.length) {
    return [head, card("No assets yet",
      h("p", {}, h("a", { href: "#/accounts" }, "Add an account"), " with a balance to see the split."), debts)];
  }
  return [head,
    card("By class", h("div", { class: "allocation" }, donut(data.classes),
      h("table", { class: "legend" }, data.classes.map((c) => h("tr", {},
        h("td", {}, h("span", { class: "swatch", style: `background:var(${classColour(c.class)})` }), c.class),
        h("td", { class: "money" }, fmtGBP(c.pence)), h("td", { class: "money" }, `${c.percent}%`))),
        h("tr", {}, h("th", {}, "Total"), h("th", { class: "money" }, fmtGBP(data.total_pence)), h("th", {})))),
      debts),
    targetEditor(data)];
}
