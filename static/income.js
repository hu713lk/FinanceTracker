"use strict";

/* Income and take-home pay. Uses the helpers in app.js, which loads after this file. */

const REGION_NAMES = [["england", "England"], ["wales", "Wales"], ["northern_ireland", "Northern Ireland"],
  ["scotland", "Scotland"]];
const PENSION_WAYS = [["salary_sacrifice", "Salary sacrifice"], ["net_pay", "Net pay (before tax)"],
  ["relief_at_source", "Relief at source (after tax)"]];
const LOAN_PLANS = [["", "None"], ["plan1", "Plan 1"], ["plan2", "Plan 2"], ["plan4", "Plan 4"], ["plan5", "Plan 5"]];

function incomeForm(plan, accounts) {
  const money = (label, pence, attrs) => field(label, { inputmode: "decimal", autocomplete: "off",
    value: pence ? priceText(pence) : "", ...attrs });
  const percent = (label, value, attrs) => field(label, { type: "number", min: 0, max: 100, step: "any", value, ...attrs });
  const p = plan || {};
  const [salaryLabel, salary] = money("Salary a year, before tax (£)", p.salary_pence, { required: true });
  const [bonusLabel, bonus] = money("Bonus a year (£, optional)", p.bonus_pence);
  const [regionLabel, region] = select("Where you live", REGION_NAMES, p.region);
  const [loanLabel, loan] = select("Student loan", LOAN_PLANS, p.loan_plan || "");
  const postgraduate = h("input", { type: "checkbox", checked: p.postgraduate });

  const [ownLabel, own] = percent("You pay (% of salary)", p.pension_percent ?? 0, { required: true });
  const [employerLabel, employer] = percent("Employer pays (% of salary)", p.employer_percent ?? 0, { required: true });
  const [wayLabel, way] = select("How you pay it", PENSION_WAYS, p.pension_type);
  const pensions = accounts.filter((a) => a.type === "pension");
  const known = (list, id) => (list.some((a) => a.id === id) ? id : "");
  const [pensionLabel, pension] = select("Goes into", [["", "Not tracked here"], ...pensions.map((a) => [a.id, a.name])],
    known(pensions, p.pension_account_id));

  const [spendLabel, spend] = money("Spending a month (£)", p.spending_monthly_pence,
    { required: true, value: plan ? priceText(p.spending_monthly_pence) : "" });
  const savers = accounts.filter((a) => !a.is_liability && a.type !== "property");
  const [intoLabel, into] = select("Put what is left into", [["", "Nowhere"], ...savers.map((a) => [a.id, a.name])],
    known(savers, p.leftover_account_id));
  // Optional: with a balance, projections stop the repayments once it is paid off or written off.
  const balances = [["plan", "Student loan"], ["postgraduate", "Postgraduate loan"]].map(([key, title]) => {
    const saved = (p.loan_balances || {})[key];
    const [balanceLabel, balance] = money(`${title} still owed (£, optional)`, null,
      { value: saved ? priceText(saved.balance_pence) : "" });
    const [interestLabel, interest] = field("Interest a year (%)", { type: "number", min: 0, max: 20, step: "any",
      value: saved ? saved.interest_percent : "" });
    const [endLabel, end] = field("Written off in April of (optional)", { type: "number", min: 2000, max: 2100,
      value: saved ? saved.written_off : "", placeholder: "e.g. 2050" });
    const row = h("div", { class: "fields" }, balanceLabel, interestLabel, endLabel);
    return { key, row, read: () => ({ balance: balance.value,
      interest: interest.value.trim() ? Number(interest.value) : null,
      written_off: end.value.trim() ? Number(end.value) : null }) };
  });
  const loanNote = h("p", { class: "muted" }, "Your balance and interest rate are in your student loan account. Without a " +
    "balance, repayments carry on for as long as you earn enough. Plan 1 loans are usually written off 25 years after the " +
    "April you were first due to repay, Plan 2, Plan 4 and postgraduate loans after 30, and Plan 5 after 40. ",
    h("a", { href: "https://www.gov.uk/repaying-your-student-loan/when-your-student-loan-gets-written-off-or-cancelled",
      target: "_blank", rel: "noopener noreferrer" }, "Check on GOV.UK"), ".");
  const showLoans = () => {
    balances[0].row.hidden = !loan.value;
    balances[1].row.hidden = !postgraduate.checked;
    loanNote.hidden = !loan.value && !postgraduate.checked;
  };
  loan.addEventListener("change", showLoans);
  postgraduate.addEventListener("change", showLoans);
  showLoans();
  const [riseLabel, rise] = percent("Pay rise a year (%, optional)", p.pay_rise_percent ?? "",
    { max: 20, placeholder: "none" });

  const number = (input, what) => {
    if (!input.value.trim()) throw new Error(`Enter ${what}`);
    return Number(input.value);
  };
  return card("Your income", h("form", { class: "stack", onsubmit: (event) => {
    event.preventDefault();
    act(() => api("PUT", "/api/income", {
      salary: salary.value, bonus: bonus.value, region: region.value, loan_plan: loan.value,
      postgraduate: postgraduate.checked, pension_percent: number(own, "your pension percentage"),
      employer_percent: number(employer, "your employer's percentage"), pension_type: way.value,
      pension_account_id: pension.value, spending: spend.value, leftover_account_id: into.value,
      pay_rise_percent: rise.value.trim() ? Number(rise.value) : null,
      loans: Object.fromEntries(balances.filter((b) => !b.row.hidden).map((b) => [b.key, b.read()])) }));
  } },
    h("h3", {}, "Pay"),
    h("div", { class: "fields" }, salaryLabel, bonusLabel, regionLabel, loanLabel,
      h("label", { class: "check" }, postgraduate, "Postgraduate loan as well")),
    balances.map((b) => b.row), loanNote,
    h("h3", {}, "Pension"),
    h("div", { class: "fields" }, ownLabel, employerLabel, wayLabel, pensionLabel),
    h("p", { class: "muted" }, "Your payslip or employer can tell you which way you pay. For relief at source, enter the " +
      "percentage including tax relief. While your income is switched on, these replace the monthly figures on the " +
      "account you choose."),
    h("h3", {}, "What you do with it"),
    h("div", { class: "fields" }, spendLabel, intoLabel, riseLabel),
    h("p", {}, "Not sure what you spend? ", h("a", { href: "#/spending" }, "Work it out from your bank statements"), "."),
    h("p", { class: "muted" }, "Leave out of spending anything already paid into an account here, and payments saved on " +
      "a card, loan or mortgage. Those are taken off for you. With a pay rise, spending goes up by the inflation rate " +
      "on the Portfolio page. Without one, pay and spending both stay as they are."),
    h("div", {}, h("button", { class: "primary" }, plan ? "Save" : "Work out my take-home"))));
}

function takeHomeCard(data) {
  const { now, plan } = data;
  const { pay } = now;
  const row = (name, pence, strong) => h("tr", {}, [name, fmtGBP(pence), fmtGBP(pence / 12)].map((text, i) =>
    h(strong ? "th" : "td", { class: i ? "money" : "" }, text)));
  return card(`Take-home pay, ${data.tax_year}`,
    h("div", { class: "tiles" },
      h("div", {}, h("p", { class: "figure" }, fmtGBP(pay.take_home_pence)), h("p", { class: "muted" }, "a year")),
      h("div", {}, h("p", { class: "figure" }, fmtGBP(now.take_home_monthly_pence)),
        h("p", { class: "muted" }, plan.bonus_pence
          ? `a month on average. ${fmtGBP(data.normal_month_pence)} in a month without the bonus.` : "a month"))),
    h("div", { class: "scroll" }, h("table", {},
      h("tr", {}, h("th", {}, ""), h("th", { class: "money" }, "A year"), h("th", { class: "money" }, "A month")),
      row("Salary and bonus", pay.gross_pence),
      row("Income Tax", -pay.tax_pence),
      row("National Insurance", -pay.insurance_pence),
      (plan.loan_plan || plan.postgraduate) && row("Student loan", -pay.loan_pence),
      plan.pension_percent > 0 && row("Your pension", -pay.pension_paid_pence),
      row("Take-home", pay.take_home_pence, true))),
    Object.entries(data.loan_ends).map(([name, end]) => h("p", {},
      `${name === "plan" ? "Student loan" : "Postgraduate loan"}: `, !end ? "not cleared within 60 years at this rate."
        : `${end.how === "repaid" ? "paid off" : "written off"} ${end.years ? `in about ${plural(end.years, "year")}`
          : "within a year"}. Projections add what that frees up.`)),
    plan.pension_type === "relief_at_source" && plan.pension_percent > 0 && h("p", { class: "muted" },
      `Your provider adds tax relief, so ${fmtGBP(pay.pension_saved_pence)} a year reaches your pension. If you pay ` +
      "more than 20% tax you can claim the rest back from HMRC. That is not included."));
}

function leftoverCard(data) {
  const { now, plan, commitments } = data;
  const left = now.leftover_monthly_pence;
  const into = data.leftover_account;
  const row = (name, pence) => h("tr", {}, h("td", {}, name), h("td", { class: "money" }, fmtGBP(pence)));
  const later = data.overspend_in_years;
  const rises = data.leftover_by_year;
  return card("Left over each month",
    h("p", { class: left < 0 ? "figure bad" : "figure" }, fmtGBP(left)),
    left < 0 && h("p", { class: "warning", role: "alert" },
      `⚠ You are spending ${fmtGBP(-left)} a month more than you bring in. Nothing is added to your projections.`),
    left >= 0 && later !== null && h("p", { class: "warning", role: "alert" },
      `⚠ In about ${plural(later, "year")} you would be spending more than you bring in. Nothing is added while that lasts.`),
    left > 0 && h("p", {}, !into ? h("span", { class: "warning" },
      "Not in your projections yet. Choose an account for it below.")
      : plan.enabled ? ["Added to ", h("a", { href: `#/accounts/${into.id}` }, into.name), " in your projections."]
        : `Would go into ${into.name}, but your income is switched off on the Portfolio page.`),
    h("table", {},
      row("Take-home", now.take_home_monthly_pence),
      row("Spending", -now.spending_monthly_pence),
      commitments.map((c) => row(DEBT_TYPES.includes(c.type) ? `${c.name} payment` : `Paid into ${c.name}`,
        -c.monthly_pence)),
      h("tr", {}, h("th", {}, "Left over"), h("th", { class: "money" }, fmtGBP(left)))),
    left >= 0 && rises && rises.length > 1 && h("p", { class: "muted" }, (plan.pay_rise_percent === null ? "As your student loan ends: " : "With your pay rise and inflation: ") +
      [1, 5, 10, 20].filter((n) => n < rises.length)
        .map((n) => `${fmtGBP(rises[n])} a month in ${plural(n, "year")}`).join(", ") + "."),
    data.over_isa_allowance && h("p", { class: "warning" }, "⚠ This would pay more into ISAs than one year's allowance."));
}

function pensionIncomeCard(data) {
  const { now, plan, pension_account: account } = data;
  if (!plan.pension_percent && !plan.employer_percent && !account) return null;
  const total = now.own_pension_monthly_pence + now.employer_monthly_pence;
  return card("Into your pension each month",
    h("p", { class: "percent" }, fmtGBP(total)),
    h("p", { class: "muted" }, `You ${fmtGBP(now.own_pension_monthly_pence)}, employer ` +
      `${fmtGBP(now.employer_monthly_pence)}.`),
    account ? h("p", {}, plan.enabled ? "In projections this replaces the " : "If switched on, this would replace the ",
      `${fmtGBP(account.replaced_monthly_pence)} a month saved on `,
      h("a", { href: `#/accounts/${account.id}` }, account.name), ".")
      : h("p", { class: "warning" }, "Not in your projections. Choose a pension account below."),
    data.over_pension_allowance && h("p", { class: "warning" },
      "⚠ This is more than your pension annual allowance."));
}

async function incomePage() {
  const [data, { accounts }] = await Promise.all([api("GET", "/api/income"), api("GET", "/api/accounts")]);
  return [h("h1", {}, "Income"),
    h("p", { class: "muted" }, "Your take-home pay from one job, and what is left to save. An estimate, not tax advice."),
    data.rates_outdated && h("p", { class: "warning" },
      `⚠ These are the ${data.tax_year} tax rates, and a new tax year has started. Look for a newer version of the app.`),
    data.configured && [takeHomeCard(data), leftoverCard(data), pensionIncomeCard(data)],
    incomeForm(data.plan, accounts),
    card("How it is worked out", h("ul", {}, [
      `Official ${data.tax_year} rates, with the standard tax code (1257L) and National Insurance category A.`,
      "You are paid monthly, with any bonus in one month. Pension percentages are of salary, not bonus.",
      "With a pay rise, tax bands stay put until April 2031 (set in law, except in Scotland where it is assumed) " +
        "and then rise with inflation. Most student loan thresholds rise with inflation sooner.",
      "From April 2029, salary sacrifice over £2,000 a year pays National Insurance.",
      "Pay stops at the retirement age saved on the Retirement page, if there is one. Where you live is used for tax there too.",
      "Student loans are repaid for as long as you earn enough, or until the balance you enter is paid off or written off.",
      "Left out: self-employment, dividends, rental income, second jobs, a partner's income and benefits.",
    ].map((text) => h("li", {}, text))))];
}
