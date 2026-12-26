"use strict";

/* Portfolio projection and goals. Uses the helpers in app.js, which loads after this file. */

const DISCLAIMER = "Assumptions, not a forecast.";

/** The same day `months` later, or that month's last day if it is shorter. */
function addMonths(date, months) {
  const last = new Date(date.getFullYear(), date.getMonth() + months + 1, 0).getDate();
  return new Date(date.getFullYear(), date.getMonth() + months, Math.min(date.getDate(), last));
}

const monthYear = (date) => date.toLocaleDateString("en-GB", { month: "short", year: "numeric" });

/* Goals on the Dashboard */

function goalRow(goal, status, netPence, hasAccounts) {
  const percent = Math.max(0, Math.min(100, netPence / goal.amount_pence * 100));
  const shown = Math.floor(percent);
  let verdict;
  if (status.on_track) {
    verdict = h("strong", { class: "good" }, "On track");
  } else if (!hasAccounts) {
    verdict = h("span", {}, "Add an account to see whether you are on track.");
  } else if (!status.reachable) {
    verdict = h("strong", { class: "bad" },
      `${fmtGBP(status.gap_pence)} behind. Saving more each month will not get there in time.`);
  } else {
    verdict = h("strong", { class: "bad" },
      `${fmtGBP(status.gap_pence)} behind: add ${fmtGBP(status.required_extra_monthly_pence)} a month`);
  }
  return h("div", { class: "goal" },
    h("div", { class: "ring-row" },
      graphic(ring(percent, `${goal.name}: ${shown}% of the way`)),
      h("div", {},
        h("strong", {}, goal.name), h("span", { class: "percent goal-percent" }, ` ${shown}%`),
        h("div", {}, `${fmtGBP(goal.amount_pence)} by ${fmtDate(goal.target_date)}`),
        h("div", { class: "muted" }, `Projected then: ${fmtGBP(status.projected_pence)}`),
        h("div", {}, verdict),
        goal.target_date <= localISO(new Date()) && h("div", { class: "muted" },
          "The target date is today or has passed, so this is worked out over 1 month."))),
    h("button", { type: "button", class: "danger", "aria-label": `Delete goal ${goal.name}`,
      onclick: () => act(async () => {
        await api("DELETE", `/api/targets/${goal.id}`);
        offerUndo(goal.name, `/api/targets/${goal.id}/restore`);
      }) }, "Delete"));
}

function milestoneList(milestones, hasAccounts) {
  return h("ul", { class: "milestones" }, milestones.map((m) => h("li", {},
    h("strong", {}, fmtGBP(m.amount_pence).replace(/\.00$/, "")), " ",
    m.reached ? h("span", { class: "good" }, "reached")
      : h("span", { class: "muted" }, !hasAccounts ? "add an account to get a date"
        : m.months_to_reach === null ? "not within 60 years"
          : `about ${monthYear(addMonths(new Date(), m.months_to_reach))}`))));
}

async function goalCard(netPence, hasAccounts) {
  const [{ targets }, { milestones, months_to_retirement: retiring }, settings] = await Promise.all([
    api("GET", "/api/targets"), api("GET", "/api/milestones"), api("GET", "/api/settings")]);
  const statuses = await Promise.all(targets.map((t) => api("GET", `/api/targets/${t.id}/status`)));
  const [nameLabel, name] = field("Goal name", { required: true });
  const [amountLabel, amount] = field("Amount (£)", { required: true, placeholder: "e.g. 100k" });
  const [dateLabel, date] = field("By date", { required: true, placeholder: "DD/MM/YYYY" });
  return card("Goals",
    h("p", { class: "muted" }, DISCLAIMER, settings.real_terms ? " Shown in today's money." : "",
      retiring !== null && " After you retire, nothing is paid in, and your spending and tax are taken off."),
    targets.map((goal, i) => goalRow(goal, statuses[i], netPence, hasAccounts)),
    h("details", { open: !targets.length }, h("summary", {}, "Set a goal"),
      form(() => api("POST", "/api/targets",
        { name: name.value, amount: amount.value, target_date: parseDate(date.value) }),
        nameLabel, amountLabel, dateLabel, h("button", { class: "primary" }, "Set goal"))),
    h("h3", {}, "Next milestones"), milestoneList(milestones, hasAccounts));
}

/** How past projections compare with what happened. Nothing until the first check-in. */
async function onPlanCard() {
  const data = await api("GET", "/api/forecasts");
  if (!data.started) return null;
  if (!data.main) {
    return card("Are you on plan?", h("p", { class: "muted" },
      `Saved a projection on ${fmtDate(data.started)}. After a check-in at least four weeks later, this shows whether you ` +
      "are ahead of it or behind."));
  }
  const words = (pence) => `${fmtGBP(Math.abs(pence))} ${pence >= 0 ? "ahead" : "behind"}`;
  const { main } = data;
  return card("Are you on plan?",
    h("p", { class: `percent ${main.difference_pence >= 0 ? "good" : "bad"}` }, words(main.difference_pence)),
    h("p", {}, `On ${fmtDate(main.date)} the app projected ${fmtGBP(main.expected_pence)} by ${fmtDate(data.as_of)}. ` +
      `You have ${fmtGBP(data.actual_pence)}.`),
    data.all.length > 1 && h("details", {}, h("summary", {}, "Compare with other check-ins"),
      h("div", { class: "scroll" }, h("table", {},
        h("tr", {}, ["Projected on", "Expected by now", "Difference"].map((t) => h("th", {}, t))),
        data.all.map((f) => h("tr", {}, h("td", {}, fmtDate(f.date)), h("td", {}, fmtGBP(f.expected_pence)),
          h("td", { class: f.difference_pence >= 0 ? "good" : "bad" }, words(f.difference_pence))))))),
    h("p", { class: "muted" }, "Adding or deleting an account changes this too, not just saving and growth."));
}

/* Portfolio screen */

async function portfolioPage() {
  const [settings, worth, first, income] = await Promise.all([
    api("GET", "/api/settings"), api("GET", "/api/networth"), api("GET", "/api/portfolio?years=0"),
    api("GET", "/api/income")]);
  const title = h("h1", {}, "Portfolio");
  if (!first.assumptions.length) {
    return [title, card("Nothing to project yet",
      h("p", {}, h("a", { href: "#/accounts" }, "Add an account"), " to see where it could go."))];
  }
  const assets = first.assumptions.filter((a) => !a.is_liability);
  const repaid = (a) => a.is_liability && a.current_pence > 0 && a.terms && a.terms.monthly_payment_pence;
  const targets = [...assets.filter((a) => a.type !== "property").map((a) => [a.account_id, a.name]),
    ...first.assumptions.filter(repaid).map((a) => [a.account_id, `${a.name} (overpay)`])];
  const summary = h("p", { class: "percent", "aria-live": "polite" });
  const note = h("p", { class: "warning", role: "alert" });
  const retireNote = h("p", { class: "muted" });
  const lines = [
    { label: "So far", colour: "--series-1", data: [{ x: 0, y: 0 }] },
    { label: "Projected", colour: "--series-2", dash: true, data: [{ x: 0, y: 0 }] },
    { label: "Good markets", colour: "--series-3", dash: true, data: [{ x: 0, y: 0 }] },
    { label: "Poor markets", colour: "--series-4", dash: true, data: [{ x: 0, y: 0 }] },
  ];
  const [chart, handle] = lineChart("Net worth so far and projected", lines,
    (x) => monthYear(new Date(Math.round(x) * DAY)), "nearest");

  const years = h("input", { type: "range", min: 0, max: 60, value: 20, "aria-label": "Years" });
  const yearsText = h("output", {}, "20");
  const real = h("input", { type: "checkbox", checked: settings.real_terms });
  const markets = h("input", { type: "checkbox", checked: true });
  const inflation = h("input", { type: "number", min: 0, max: 20, step: "any",
    value: settings.inflation, "aria-label": "Inflation (%)" });
  const shift = h("input", { type: "range", min: -3, max: 3, step: 0.5, value: 0,
    "aria-label": "Rate change (percentage points)" });
  const shiftText = h("output", {}, "0");
  const [extraLabel, extra] = field("Extra per month (£)", {});
  const [intoLabel, into] = select("Into", targets);
  const [stopLabel, stop] = field("Stop contributions after (years)",
    { type: "number", min: 0, max: 60, step: "any", placeholder: "never" });

  // What projections really pay in, where that is not the typed figure.
  const paidNotes = new Map();
  const showPaid = (list) => list.forEach((a) => {
    const el = paidNotes.get(a.account_id);
    if (el) el.textContent = (a.projected_monthly_pence === undefined ? ""
      : `Projections use ${fmtGBP(a.projected_monthly_pence)} (${a.from_income ? "from your income"
        : "regular payments and employer"}). `) + (a.bonus_monthly_pence
      ? `The ${fmtGBP(a.bonus_monthly_pence)} government bonus is added for you.` : "");
  });

  function showRetirement({ months_to_retirement: months, depleted_month: out, gap_from_month: gap }, count) {
    const link = (text) => h("a", { href: "#/retirement" }, text);
    if (months === null) {
      retireNote.replaceChildren("Money is paid in for as long as you look ahead. ",
        link("Save a retirement age"), " to stop it then and take off what you spend.");
    } else if (months < count * 12) {
      const when = (month) => monthYear(addMonths(new Date(), month));
      retireNote.replaceChildren(months ? `You retire in ${when(months)}. From then, nothing is paid in, and `
        : "You have retired. Nothing is paid in, and ", "your ", link("retirement spending"), " and tax are taken off. ",
        gap !== null ? h("strong", { class: "bad" }, `⚠ From about ${when(gap)} the money you can reach does not cover it.`)
          : out !== null ? h("strong", { class: "bad" }, `⚠ Your savings run out in about ${when(out)}.`) : "");
    } else {
      retireNote.replaceChildren();
    }
  }

  let latest = 0;
  let timer;
  async function load() {
    const ticket = ++latest;
    const count = Number(years.value);
    const query = new URLSearchParams({ years: count, rate_shift: shift.value, stop_after: stop.value });
    const amount = extra.value.replace(/,/g, "").trim();
    if (amount && targets.length) query.set("extra", `${into.value}:${amount}`);
    try {
      const [cash, today] = await Promise.all([0, 1].map((flag) =>
        api("GET", `/api/portfolio?${query}&real=${flag}${markets.checked && flag === Number(real.checked) ? "&markets=1" : ""}`)));
      if (ticket !== latest || !handle.chart) return;
      const now = new Date();
      const nowX = datePoint(localISO(now), 0).x;
      const past = worth.history.map((p) => datePoint(p.date, p.net_pence));
      if (past.length && past[past.length - 1].x < nowX) past.push({ x: nowX, y: worth.net_pence });
      const shown = real.checked ? today : cash;
      const dated = (months) => months.map((p) => datePoint(localISO(addMonths(now, p.month)), p.net_pence));
      const future = dated(shown.months);
      const { chart: drawn } = handle;
      drawn.data.datasets[0].data = past;
      drawn.data.datasets[1].data = future;
      ["good", "poor"].forEach((kind, i) => {
        drawn.data.datasets[i + 2].data = shown.markets ? dated(shown.markets[kind]) : [];
        drawn.data.datasets[i + 2].hidden = !shown.markets;
      });
      drawn.data.datasets.forEach((set) => { set.pointRadius = set.data.length > 30 ? 0 : 3; });
      const xs = [...past, ...future].map((p) => p.x);
      drawn.options.scales.x.min = Math.min(...xs);
      drawn.options.scales.x.max = Math.max(Math.max(...xs), Math.min(...xs) + 1);
      // About five dates across, however long the span.
      drawn.options.scales.x.ticks.stepSize = Math.ceil((drawn.options.scales.x.max - drawn.options.scales.x.min) / 5);
      drawn.update();
      showPaid(cash.assumptions);
      showRetirement(cash, count);
      summary.textContent = `In ${count} ${count === 1 ? "year" : "years"}: ${fmtGBP(cash.end_pence)} ` +
        `(${fmtGBP(today.end_pence)} in today's money)`;
      note.textContent = cash.short_events.map((e) =>
        `⚠ “${e.name}” costs ${fmtGBP(e.short_pence)} more than its account would have.`).join(" ");
    } catch (err) {
      if (ticket !== latest) return;
      note.textContent = err.message;
      summary.textContent = "";
    }
  }
  const update = () => { clearTimeout(timer); timer = setTimeout(load, 150); };
  years.addEventListener("input", () => { yearsText.value = years.value; update(); });
  shift.addEventListener("input", () => {
    shiftText.value = (shift.value > 0 ? "+" : "") + shift.value;
    update();
  });
  [extra, stop].forEach((input) => input.addEventListener("input", update));
  into.addEventListener("change", update);
  markets.addEventListener("change", update);
  const remember = () => act(async () => {
    if (!inflation.value.trim()) throw new Error("Enter an inflation rate");
    await api("PUT", "/api/settings", { real_terms: real.checked, inflation: Number(inflation.value) });
    await load();
  }, false);
  real.addEventListener("change", remember);
  inflation.addEventListener("change", remember);
  const useIncome = h("input", { type: "checkbox", role: "switch", checked: income.configured && income.plan.enabled });
  useIncome.addEventListener("change", () => act(async () => {
    try {
      await api("PUT", "/api/income/enabled", { enabled: useIncome.checked });
    } catch (err) {
      useIncome.checked = !useIncome.checked;
      throw err;
    }
    await load();
  }, false));
  const incomeRow = income.configured
    ? h("div", {}, h("div", { class: "toolbar start" }, h("label", { class: "check" }, useIncome, "Include my income"),
      h("a", { href: "#/income" }, "Edit income")),
      h("p", { class: "muted" }, "Also changes Goals and Retirement."),
      income.now.leftover_monthly_pence < 0 && h("p", { class: "warning" },
        "⚠ You are spending more than you bring in, so nothing left over is added."))
    : h("p", {}, h("a", { href: "#/income" }, "Add your income"), " to include what you have left each month.");

  const rows = first.assumptions.map((a) => {
    const name = h("td", {}, typeIcon(a.type), a.name);
    if (a.is_liability) {
      return h("tr", {}, name, h("td", { colspan: 3, class: "muted" }, repaid(a)
        ? `${fmtGBP(a.current_pence)} owed, paying ${fmtGBP(a.terms.monthly_payment_pence)} a month at ${a.terms.apr}% APR`
        : `${fmtGBP(a.current_pence)} owed, held flat`));
    }
    const rate = h("input", { type: "number", step: "any", value: a.annual_rate,
      "aria-label": `${a.name} growth rate (%)` });
    const monthly = h("input", { value: (a.monthly_contribution_pence / 100).toFixed(2),
      "aria-label": `${a.name} monthly contribution` });
    const state = h("span", { class: "muted", role: "status" });
    const store = () => act(async () => {
      state.textContent = "";
      if (!rate.value.trim()) throw new Error("Enter a growth rate");
      await api("PUT", `/api/accounts/${a.account_id}/assumptions`,
        { annual_rate: Number(rate.value), monthly_contribution: monthly.value });
      state.textContent = "Saved";
      await load();
    }, false);
    rate.addEventListener("change", store);
    monthly.addEventListener("change", store);
    const paid = h("div", { class: "muted" });
    paidNotes.set(a.account_id, paid);
    return h("tr", {}, name, h("td", {}, rate), h("td", {}, monthly, paid),
      h("td", {}, state));
  });

  showPaid(first.assumptions);
  pending.push(load);   // queued after the chart, so the chart exists
  return [title,
    card(null, h("p", { class: "muted" }, DISCLAIMER, " Debts with no monthly payment saved are held flat."),
      summary, note, retireNote, chart,
      h("div", { class: "control" }, h("span", {}, "Years"), years, yearsText),
      h("div", { class: "toolbar" },
        h("label", { class: "check" }, real, "Show in today's money"),
        h("label", { class: "check" }, markets, "Show good and poor markets"),
        h("label", { class: "check" }, "Inflation (%)", inflation)),
      incomeRow,
      h("p", { class: "muted" }, "Poor markets: investments and pensions grow 2 points a year less, and fall 30% as you retire. " +
        "Good markets: they grow 2 points more. Cash is not affected. These are examples, not limits."),
      h("p", {}, h("a", { href: "#/events" }, "Add an event"), ", such as an inheritance, a new car or a career break.")),
    card("What if",
      h("div", { class: "control" }, h("span", {}, "Rate change (points)"), shift, shiftText),
      targets.length ? h("form", { onsubmit: (event) => event.preventDefault() },
        extraLabel, intoLabel, stopLabel) : h("p", { class: "muted" }, "Add an account to save into first."),
      h("p", { class: "muted" }, "What-ifs are not saved. To keep some and compare them, use ",
        h("a", { href: "#/scenarios" }, "Scenarios"), ".")),
    card("Assumptions by account", h("div", { class: "scroll" }, h("table", {},
      h("tr", {}, h("th", {}, "Account"), h("th", {}, "Growth a year (%)"),
        h("th", {}, "Paid in a month (£)"), h("th", {})), rows)))];
}
