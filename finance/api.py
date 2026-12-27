"""Tiny JSON router. Handlers are called as handler(conn, query, body, **path_params)."""
import datetime
import hashlib
import math
import os
import re
import sqlite3

from . import accounts, allocation, assumptions, backups, card_payments, checkin, csvio, debt, defaults, events, forecasts, holdings, income, isa, migrate, notes, pension, portfolio, pots, projection, recurring, reminders, report, retirement, sample, scenarios, settings, spending, targets, version
from .money import format_gbp, parse_pence
from .validate import NotFound, list_deleted

_ROUTES = []


class Raw:
    """A non-JSON response, such as a file download."""

    def __init__(self, content_type: str, data: bytes, filename: str):
        self.content_type = content_type
        self.data = data
        self.filename = filename


def _database(conn) -> str:
    return conn.execute("PRAGMA database_list").fetchone()["file"]


def route(method: str, pattern: str):
    # <id> segments are positive integers, passed to the handler as ints.
    regex = re.compile(re.sub(r"(?<!\?P)<(\w+)>", r"(?P<\1>[0-9]{1,15})", pattern))

    def register(handler):
        _ROUTES.append((method, regex, handler))
        return handler

    return register


def dispatch(conn, method: str, path: str, query: dict, body: dict):
    for route_method, regex, handler in _ROUTES:
        match = regex.fullmatch(path)
        if match and route_method == method:
            params = {k: v if k == "name" else int(v) for k, v in match.groupdict().items()}
            try:
                result = handler(conn, query, body, **params)
            except checkin.CheckinError as err:
                fields = {str(k): v for k, v in err.errors.items()}
                price_fields = {str(k): v for k, v in err.price_errors.items()}
                return 400, {"error": str(err), "fields": fields, "price_fields": price_fields}
            except ValueError as err:
                return 400, {"error": str(err)}
            except NotFound as err:
                return 404, {"error": str(err)}
            return 200, result
    return 404, {"error": "Not found"}


@route("GET", "/api/health")
def _health(conn, query, body):
    return {"ok": True, "app": "finance-tracker"}


@route("GET", "/api/version")
def _version(conn, query, body):
    return {"app_version": version.VERSION, "schema_version": migrate.current_version(conn)}


@route("GET", "/api/backups")
def _list_backups(conn, query, body):
    path = _database(conn)
    return {"backups": backups.list_backups(backups.folder_for(path)), "second_folder": backups.second_folder(path)}


@route("PUT", "/api/backups/folder")
def _set_second_folder(conn, query, body):
    path = _database(conn)
    backups.set_second_folder(conn, path, body.get("folder"))
    return {"ok": True, "second_copy": _second_copy(path)}


def _second_copy(path) -> str:
    try:
        return "made" if backups.copy_to_second(path) else "none"
    except OSError:
        return "failed"


@route("POST", "/api/backups")
def _make_backup(conn, query, body):
    path = _database(conn)
    try:
        made = backups.create_backup(path, backups.folder_for(path), "manual")
    except (OSError, sqlite3.Error):
        raise ValueError("Could not write to the backups folder. Check the disk is not full.")
    return {"name": os.path.basename(made), "second_copy": _second_copy(path)}


@route("GET", r"/api/backups/(?P<name>finance-[0-9]{8}-[0-9]{6}-[a-z0-9-]+\.db)")
def _download_backup(conn, query, body, name):
    try:
        with open(os.path.join(backups.folder_for(_database(conn)), name), "rb") as handle:
            return Raw("application/octet-stream", handle.read(), name)
    except OSError:
        raise NotFound("That backup no longer exists")


@route("GET", "/api/report")
def _report(conn, query, body):
    return report.from_query(conn, query, datetime.date.today().isoformat())


@route("GET", "/api/instance")
def _instance(conn, query, body):
    folder = os.path.dirname(os.path.realpath(conn.execute("PRAGMA database_list").fetchone()["file"]))
    return {"data": hashlib.sha256(
        os.path.normcase(folder).encode("utf-8", "surrogatepass")).hexdigest()}


@route("GET", "/api/accounts")
def _list_accounts(conn, query, body):
    listed = accounts.list_accounts(conn)
    for account in listed:
        if account.get("terms"):
            account["terms"] = _percent_terms(account["terms"])
    return {"accounts": listed}


def _percent_terms(terms):
    return terms and dict(terms, apr=round(terms["apr"] * 100, 4))


@route("POST", "/api/accounts")
def _create_account(conn, query, body):
    opening = body.get("opening_balance")
    if opening is None or (isinstance(opening, str) and not opening.strip()):
        opening_pence = None
    else:
        opening_pence = parse_pence(opening)
    return {"id": accounts.create_account(
        conn, body.get("name"), body.get("type"), body.get("provider", ""),
        opening_pence, body.get("date"))}


@route("PUT", "/api/accounts/<id>")
def _update_account(conn, query, body, id):
    accounts.update_account(conn, id, body.get("name"), body.get("type"), body.get("provider"))
    return {"ok": True}


@route("DELETE", "/api/accounts/<id>")
def _delete_account(conn, query, body, id):
    accounts.delete_account(conn, id)
    return {"ok": True}


@route("POST", "/api/accounts/<id>/snapshots")
def _set_balance(conn, query, body, id):
    accounts.set_balance(conn, id, body.get("date"), parse_pence(body.get("amount")))
    return {"ok": True}


def _period(query):
    return accounts.period_start(query.get("period", "all"), datetime.date.today().isoformat())


@route("GET", "/api/accounts/<id>/snapshots")
def _list_snapshots(conn, query, body, id):
    return {"snapshots": accounts.list_snapshots(conn, id, _period(query))}


@route("GET", "/api/networth")
def _net_worth(conn, query, body):
    return dict(accounts.net_worth(conn), history=accounts.net_worth_history(conn, _period(query)))


def _number(query, key, default, kind=float):
    try:
        return kind(query.get(key, default))
    except ValueError:
        raise ValueError("Enter a number for %s" % key) from None


@route("GET", "/api/projection")
def _projection(conn, query, body):
    return projection.scenarios(
        parse_pence(query.get("balance", "0")),
        _number(query, "rate", 0) / 100,
        parse_pence(query.get("contribution", "0")),
        _number(query, "years", 10, int),
        _number(query, "inflation", 0) / 100)


@route("POST", "/api/accounts/<id>/contributions")
def _add_contribution(conn, query, body, id):
    isa.add_contribution(conn, id, body.get("date"), parse_pence(body.get("amount")))
    return {"ok": True}


@route("GET", "/api/isa")
def _isa(conn, query, body):
    today = datetime.date.today().isoformat()
    return isa.isa_summary(conn, query.get("tax_year") or isa.tax_year_label(today))


def _account_id(value):
    if value in (None, ""):
        return None
    if isinstance(value, bool) or not re.fullmatch(r"[0-9]{1,15}", str(value)):
        raise ValueError("Choose an account")
    return int(value)


@route("GET", "/api/pots")
def _list_pots(conn, query, body):
    return {"pots": pots.list_pots(conn, datetime.date.today().isoformat())}


@route("POST", "/api/pots")
def _create_pot(conn, query, body):
    return {"id": pots.create_pot(
        conn, body.get("name"), parse_pence(body.get("target")), body.get("target_date"),
        _account_id(body.get("account_id")))}


@route("PUT", "/api/pots/<id>")
def _update_pot(conn, query, body, id):
    changes = {key: body[key] for key in ("name", "target_date") if key in body}
    if "target" in body:
        changes["target_pence"] = parse_pence(body["target"])
    if "account_id" in body:
        changes["account_id"] = _account_id(body["account_id"])
    pots.update_pot(conn, id, **changes)
    return {"ok": True}


@route("DELETE", "/api/pots/<id>")
def _delete_pot(conn, query, body, id):
    pots.delete_pot(conn, id)
    return {"ok": True}


@route("POST", "/api/pots/<id>/add")
def _add_to_pot(conn, query, body, id):
    pots.add_to_pot(conn, id, parse_pence(body.get("amount")))
    return {"ok": True}


@route("POST", "/api/accounts/<id>/import")
def _import(conn, query, body, id):
    return csvio.import_balances(conn, id, body.get("csv"))


@route("GET", "/api/export.csv")
def _export(conn, query, body):
    # The BOM makes Excel read the file as UTF-8.
    data = csvio.export_csv(conn).encode("utf-8-sig")
    return Raw("text/csv; charset=utf-8", data, "finance-export.csv")


@route("GET", "/api/backup")
def _backup(conn, query, body):
    path = conn.execute("PRAGMA database_list").fetchone()["file"]
    return Raw("application/octet-stream", csvio.backup_bytes(path), "finance-backup.db")


@route("POST", "/api/reset")
def _reset(conn, query, body):
    if body.get("confirm") != "RESET":
        raise ValueError("Type RESET to confirm")
    csvio.reset(conn)
    return {"ok": True}


@route("POST", "/api/sample/load")
def _load_sample(conn, query, body):
    sample.load(conn, datetime.date.today().isoformat())
    return {"ok": True}


@route("POST", "/api/sample/exit")
def _exit_sample(conn, query, body):
    sample.exit(conn)
    return {"ok": True}


@route("POST", "/api/accounts/<id>/restore")
def _restore_account(conn, query, body, id):
    accounts.restore_account(conn, id)
    return {"ok": True}


@route("POST", "/api/pots/<id>/restore")
def _restore_pot(conn, query, body, id):
    pots.restore_pot(conn, id)
    return {"ok": True}


@route("GET", "/api/deleted")
def _deleted(conn, query, body):
    result = {kind: list_deleted(conn, kind) for kind in ("accounts", "pots", "targets", "holdings")}
    # A holding can only come back while its account is there.
    live = {row["id"] for row in conn.execute(
        "SELECT h.id FROM holdings h JOIN accounts a ON a.id = h.account_id WHERE a.deleted_at IS NULL")}
    result["holdings"] = [h for h in result["holdings"] if h["id"] in live]
    result["recurring"] = [
        {"id": row["id"], "deleted_at": row["deleted_at"],
         "name": "%s, %s a month" % (row["name"], format_gbp(row["monthly_pence"]))}
        for row in conn.execute(
            "SELECT r.id, r.deleted_at, r.monthly_pence, a.name FROM recurring r "
            "JOIN accounts a ON a.id = r.account_id "
            "WHERE r.deleted_at IS NOT NULL AND a.deleted_at IS NULL ORDER BY r.deleted_at DESC, r.id DESC")]
    result["notes"] = [
        {"id": row["id"], "name": row["text"][:60], "deleted_at": row["deleted_at"]}
        for row in conn.execute(
            "SELECT n.id, n.text, n.deleted_at FROM notes n LEFT JOIN accounts a ON a.id = n.account_id "
            "WHERE n.deleted_at IS NOT NULL AND a.deleted_at IS NULL ORDER BY n.deleted_at DESC, n.id DESC")]
    return result


@route("GET", "/api/settings")
def _get_settings(conn, query, body):
    return settings.get(conn)


@route("PUT", "/api/settings")
def _put_settings(conn, query, body):
    settings.update(conn, body)
    return settings.get(conn)


@route("GET", "/api/checkin")
def _get_checkin(conn, query, body):
    today = datetime.date.today().isoformat()
    recurring.apply_due(conn, today)
    return {"rows": checkin.rows(conn, today),
            "days_since_update": checkin.days_since_update(conn, today)}


@route("POST", "/api/checkin")
def _post_checkin(conn, query, body):
    balances = body.get("balances")
    if not isinstance(balances, dict):
        raise ValueError("Enter some balances")
    result = checkin.save(conn, body.get("date"),
                          {_account_id(key): value for key, value in balances.items()},
                          _by_id(body.get("prices", {})))
    forecasts.record(conn, datetime.date.today().isoformat())
    return result


@route("GET", "/api/forecasts")
def _forecasts(conn, query, body):
    return forecasts.compare(conn, datetime.date.today().isoformat())


@route("GET", "/api/events")
def _events(conn, query, body):
    return events.list_all(conn, datetime.date.today().isoformat())


@route("POST", "/api/events")
def _create_event(conn, query, body):
    return {"id": events.create(
        conn, datetime.date.today().isoformat(), body.get("kind"), body.get("name"), body.get("date"),
        _optional_pence(body.get("amount")) or 0, _account_id(body.get("account_id")), body.get("months"))}


@route("DELETE", "/api/events/<id>")
def _delete_event(conn, query, body, id):
    events.delete(conn, id)
    return {"ok": True}


@route("POST", "/api/events/<id>/restore")
def _restore_event(conn, query, body, id):
    events.restore(conn, id)
    return {"ok": True}


@route("POST", "/api/spending")
def _spending(conn, query, body):
    return spending.analyse(conn, body.get("files"), body.get("sign", "auto"))


@route("PUT", "/api/spending/rule")
def _spending_rule(conn, query, body):
    spending.set_rule(conn, body.get("name"), body.get("category"))
    return {"ok": True}


@route("PUT", "/api/income/spending")
def _income_spending(conn, query, body):
    income.set_spending(conn, parse_pence(body.get("spending")))
    return {"ok": True}


@route("GET", "/api/presets")
def _presets(conn, query, body):
    return {"pots": defaults.POT_PRESETS}


def _rate_percent(value):
    if type(value) not in (int, float):
        raise ValueError("Enter a growth rate")
    return value / 100


@route("GET", "/api/accounts/<id>/assumptions")
def _get_assumptions(conn, query, body, id):
    saved = assumptions.get(conn, id)
    result = dict(saved, annual_rate=round(saved["annual_rate"] * 100, 4))
    return _with_projected(conn, id, result)


def _with_projected(conn, account_id, entry):
    """Says what projections really use, when that is not the typed figure."""
    total = income.monthly_by_year(conn, [account_id], 1, datetime.date.today().isoformat())[account_id][0]
    if total != entry["monthly_contribution_pence"]:
        entry["projected_monthly_pence"] = total
        entry["from_income"] = account_id in income.affected(conn)
    if entry.get("type") == "lifetime_isa":
        entry["bonus_monthly_pence"] = round(min(total, isa.LIFETIME_ALLOWANCE_PENCE / 12) * isa.LIFETIME_BONUS)
    return entry


@route("PUT", "/api/accounts/<id>/assumptions")
def _put_assumptions(conn, query, body, id):
    assumptions.set(conn, id, _rate_percent(body.get("annual_rate")),
                    parse_pence(body.get("monthly_contribution")))
    return {"ok": True}


def _optional_pence(value):
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    return parse_pence(value)


@route("GET", "/api/accounts/<id>/terms")
def _get_terms(conn, query, body, id):
    return {"terms": _percent_terms(debt.get_terms(conn, id))}


@route("PUT", "/api/accounts/<id>/terms")
def _put_terms(conn, query, body, id):
    apr, term = body.get("apr"), body.get("term_months")
    if type(apr) not in (int, float):
        raise ValueError("Enter an APR")
    if term is not None and type(term) is not int:
        raise ValueError("Enter the term as a whole number of months")
    debt.set_terms(conn, id, apr / 100, parse_pence(body.get("monthly_payment")),
                   _optional_pence(body.get("credit_limit")), term, body.get("due_day", debt.KEEP))
    return {"ok": True}


@route("GET", "/api/card-payments")
def _card_payments(conn, query, body):
    return {"payments": card_payments.upcoming(conn, datetime.date.today().isoformat())}


@route("POST", "/api/accounts/<id>/card-paid")
def _card_paid(conn, query, body, id):
    card_payments.mark_paid(conn, id, body.get("date"))
    return {"ok": True}


@route("POST", "/api/accounts/<id>/card-paid/undo")
def _undo_card_paid(conn, query, body, id):
    card_payments.undo_paid(conn, id, body.get("date"))
    return {"ok": True}


@route("GET", "/api/accounts/<id>/link-mortgage")
def _get_link(conn, query, body, id):
    return {"mortgage_id": accounts.linked_mortgage(conn, id)}


@route("PUT", "/api/accounts/<id>/link-mortgage")
def _link_mortgage(conn, query, body, id):
    accounts.link_mortgage(conn, id, _account_id(body.get("mortgage_id")))
    return {"ok": True}


@route("GET", "/api/accounts/<id>/payoff")
def _payoff(conn, query, body, id):
    terms = debt.get_terms(conn, id)
    if not terms or not terms["monthly_payment_pence"]:
        raise ValueError("Save the APR and monthly payment first")
    balance = next((a["current_pence"] for a in accounts.list_accounts(conn) if a["id"] == id), 0)
    result = debt.payoff(balance, terms["apr"], terms["monthly_payment_pence"],
                         _optional_pence(query.get("extra")) or 0)
    return dict(result, balance_pence=balance, terms=_percent_terms(terms))


def _count(value):
    """A number of units, typed or sent as a number."""
    if isinstance(value, str):
        try:
            return float(value.replace(",", ""))
        except ValueError:
            pass
    elif type(value) in (int, float):
        return value
    raise ValueError("Enter a number of units")


@route("GET", "/api/accounts/<id>/holdings")
def _list_holdings(conn, query, body, id):
    return {"holdings": holdings.list_for_account(conn, id)}


@route("POST", "/api/accounts/<id>/holdings")
def _create_holding(conn, query, body, id):
    return {"id": holdings.create(
        conn, id, body.get("name"), body.get("kind"), _count(body.get("units")),
        parse_pence(body.get("cost")), body.get("unit_label"))}


@route("PUT", "/api/holdings/<id>")
def _update_holding(conn, query, body, id):
    holdings.update(
        conn, id, body.get("name"), body.get("kind"),
        _count(body["units"]) if "units" in body else None,
        parse_pence(body["cost"]) if "cost" in body else None, body.get("unit_label"))
    return {"ok": True}


@route("DELETE", "/api/holdings/<id>")
def _delete_holding(conn, query, body, id):
    holdings.delete(conn, id)
    return {"ok": True}


@route("POST", "/api/holdings/<id>/restore")
def _restore_holding(conn, query, body, id):
    holdings.restore(conn, id)
    return {"ok": True}


@route("POST", "/api/holdings/<id>/purchase")
def _buy_holding(conn, query, body, id):
    holdings.add_purchase(conn, id, _count(body.get("units")), parse_pence(body.get("cost")))
    return {"ok": True}


@route("POST", "/api/holdings/<id>/sell")
def _sell_holding(conn, query, body, id):
    holdings.sell(conn, id, _count(body.get("units")))
    return {"ok": True}


def _by_id(value) -> dict:
    """JSON object keys are text; the ids are numbers."""
    if not isinstance(value, dict):
        raise ValueError("Enter some prices")
    return {_account_id(key): item for key, item in value.items()}


@route("POST", "/api/holdings/prices")
def _record_prices(conn, query, body):
    return holdings.record_prices(conn, body.get("date"), _by_id(body.get("prices")))


@route("GET", "/api/holdings/summary")
def _holdings_summary(conn, query, body):
    return holdings.summary(conn)


@route("GET", "/api/accounts/<id>/pension")
def _get_pension(conn, query, body, id):
    return {"employer_monthly_pence": pension.get_employer_contribution(conn, id)}


@route("PUT", "/api/accounts/<id>/pension")
def _put_pension(conn, query, body, id):
    pension.set_employer_contribution(conn, id, parse_pence(body.get("employer_monthly")))
    return {"ok": True}


@route("POST", "/api/accounts/<id>/pension-contributions")
def _add_pension_contribution(conn, query, body, id):
    pension.add_contribution(conn, id, body.get("date"), parse_pence(body.get("amount")),
                             body.get("source", "employee"))
    return {"ok": True}


@route("GET", "/api/pension")
def _pension_allowance(conn, query, body):
    today = datetime.date.today().isoformat()
    return pension.allowance_summary(conn, query.get("tax_year") or isa.tax_year_label(today))


@route("GET", "/api/recurring")
def _list_recurring(conn, query, body):
    return {"rules": recurring.list_rules(conn, _account_id(query.get("account_id")))}


@route("POST", "/api/recurring")
def _create_recurring(conn, query, body):
    account_id, day = _account_id(body.get("account_id")), body.get("day_of_month")
    if account_id is None:
        raise ValueError("Choose an account")
    if type(day) is not int:
        raise ValueError("Enter the day of the month, 1 to 28")
    rule = recurring.create(conn, account_id, parse_pence(body.get("amount")), day, body.get("start_date"),
                            body.get("end_date") or None, body.get("source", "employee"))
    recurring.apply_due(conn, datetime.date.today().isoformat())
    return {"id": rule}


@route("DELETE", "/api/recurring/<id>")
def _delete_recurring(conn, query, body, id):
    recurring.delete(conn, id)
    return {"ok": True}


@route("POST", "/api/recurring/<id>/restore")
def _restore_recurring(conn, query, body, id):
    recurring.restore(conn, id)
    recurring.apply_due(conn, datetime.date.today().isoformat())
    return {"ok": True}


@route("GET", "/api/retirement")
def _retirement(conn, query, body):
    today = datetime.date.today().isoformat()
    inflation = settings.get(conn)["inflation"] / 100
    result = retirement.run(conn, today, inflation)
    if result["configured"]:
        result["plan"] = retirement.get_plan(conn)
        result["markets"] = retirement.markets(conn, today, inflation, result["plan"])
    return result


@route("PUT", "/api/retirement/settings")
def _set_retirement(conn, query, body):
    ages = [body.get(key) for key in ("retire_age", "state_pension_age", "plan_to_age")]
    other_age = body.get("other_pension_age", 65)
    if any(type(age) is not int for age in ages + [other_age]):
        raise ValueError("Enter ages as whole numbers")
    retirement.set_plan(
        conn, body.get("date_of_birth"), ages[0], parse_pence(body.get("spending")),
        _optional_pence(body.get("state_pension")) or 0, ages[1], ages[2],
        _optional_pence(body.get("other_pension")) or 0, other_age)
    return {"ok": True}


@route("GET", "/api/scenarios")
def _scenarios(conn, query, body):
    return scenarios.compare(conn, datetime.date.today().isoformat())


def _scenario(body) -> dict:
    return {"name": body.get("name"), "retire_age": body.get("retire_age"),
            "annual_spending_pence": _optional_pence(body.get("spending")),
            "extra_monthly_pence": _optional_pence(body.get("extra_monthly")) or 0,
            "account_id": _account_id(body.get("account_id")), "rate_shift": body.get("rate_shift", 0),
            "then_account_id": _account_id(body.get("then_account_id"))}


@route("POST", "/api/scenarios")
def _create_scenario(conn, query, body):
    return {"id": scenarios.create(conn, **_scenario(body))}


@route("PUT", "/api/scenarios/<id>")
def _update_scenario(conn, query, body, id):
    scenarios.update(conn, id, **_scenario(body))
    return {"ok": True}


@route("DELETE", "/api/scenarios/<id>")
def _delete_scenario(conn, query, body, id):
    scenarios.delete(conn, id)
    return {"ok": True}


@route("POST", "/api/scenarios/<id>/restore")
def _restore_scenario(conn, query, body, id):
    scenarios.restore(conn, id)
    return {"ok": True}


def _percent(value, message):
    if type(value) not in (int, float):
        raise ValueError(message)
    return value


@route("GET", "/api/income")
def _income(conn, query, body):
    today = datetime.date.today().isoformat()
    wait = retirement.months_to_retirement(conn, today)
    # Pay stops at retirement, so there is no point warning beyond it.
    years = 20 if wait is None else -(-wait // 12)
    return income.summary(conn, today, years)


@route("PUT", "/api/income")
def _set_income(conn, query, body):
    message = "Enter pension percentages as numbers"
    rise = body.get("pay_rise_percent")
    income.set_plan(
        conn, parse_pence(body.get("salary")), _optional_pence(body.get("bonus")) or 0,
        parse_pence(body.get("spending")), _percent(body.get("pension_percent"), message),
        _percent(body.get("employer_percent"), message), body.get("pension_type"), body.get("region"),
        body.get("loan_plan") or None, body.get("postgraduate", False),
        _account_id(body.get("pension_account_id")), _account_id(body.get("leftover_account_id")),
        None if rise is None else _percent(rise, "Enter the pay rise as a number"),
        _loans(body.get("loans")))
    return {"ok": True}


def _loans(sent) -> dict:
    """Only the loans with a balance typed in."""
    found = {}
    for name, loan in (sent if isinstance(sent, dict) else {}).items():
        balance = _optional_pence(loan.get("balance")) if isinstance(loan, dict) else None
        if balance is not None:
            found[name] = {"balance_pence": balance, "written_off": loan.get("written_off"),
                           "interest_percent": _percent(loan.get("interest"), "Enter the student loan interest rate")}
    return found


@route("PUT", "/api/income/enabled")
def _enable_income(conn, query, body):
    income.set_enabled(conn, body.get("enabled"))
    return {"ok": True}


@route("GET", "/api/allocation")
def _allocation(conn, query, body):
    return dict(allocation.summarise(conn), target=allocation.get_target(conn), compare=allocation.compare(conn))


@route("PUT", "/api/allocation/target")
def _set_target(conn, query, body):
    if "target" not in body:
        raise ValueError("Enter a target")
    allocation.set_target(conn, body["target"])
    return {"ok": True}


@route("GET", "/api/notes")
def _list_notes(conn, query, body):
    return {"notes": notes.list(conn, _account_id(query.get("account_id")))}


@route("POST", "/api/notes")
def _create_note(conn, query, body):
    return {"id": notes.create(conn, body.get("text"), _account_id(body.get("account_id")),
                               body.get("remind_on") or None)}


@route("PUT", "/api/notes/<id>")
def _update_note(conn, query, body, id):
    if type(body.get("done")) is not bool:
        raise ValueError("Say whether the note is done")
    notes.set_done(conn, id, body["done"])
    return {"ok": True}


@route("DELETE", "/api/notes/<id>")
def _delete_note(conn, query, body, id):
    notes.delete(conn, id)
    return {"ok": True}


@route("POST", "/api/notes/<id>/restore")
def _restore_note(conn, query, body, id):
    notes.restore(conn, id)
    return {"ok": True}


@route("GET", "/api/reminders")
def _reminders(conn, query, body):
    return {"reminders": reminders.upcoming(conn, datetime.date.today().isoformat())}


def _extra(text):
    """"3:250,7:100" -> {3: 25000, 7: 10000}"""
    result = {}
    for part in filter(None, text.split(",")):
        account_id, colon, amount = part.partition(":")
        if not colon:
            raise ValueError("Choose an account for the extra saving")
        pence = parse_pence(amount)
        if pence < 0:
            raise ValueError("Extra saving cannot be negative")
        result[_account_id(account_id)] = pence
    return result


@route("GET", "/api/portfolio")
def _portfolio(conn, query, body):
    real = query.get("real", "0")
    if real not in ("0", "1"):
        raise ValueError("Choose whether to show today's money")
    stop = _number(query, "stop_after", None) if query.get("stop_after") else None
    shift = _number(query, "rate_shift", 0)
    today = datetime.date.today().isoformat()
    if not math.isfinite(shift):
        raise ValueError("Enter a number for rate_shift")
    def project(market=None):
        return portfolio.project_portfolio(
            conn, _number(query, "years", 20, int),
            settings.get(conn)["inflation"] / 100 if real == "1" else 0.0,
            shift / 100, _extra(query.get("extra", "")), stop, retirement.drawing(conn, today), market)

    result = project()
    if query.get("markets") == "1":
        result["markets"] = {kind: project(kind)["months"] for kind in ("poor", "good")}
    result["months_to_retirement"] = retirement.months_to_retirement(conn, today)
    result["assumptions"] = []
    for account in accounts.list_accounts(conn):
        saved = assumptions.get(conn, account["id"])
        result["assumptions"].append({
            "account_id": account["id"], "name": account["name"], "type": account["type"],
            "is_liability": account["is_liability"], "current_pence": account["current_pence"],
            "annual_rate": round(saved["annual_rate"] * 100, 4),
            "monthly_contribution_pence": saved["monthly_contribution_pence"]})
        if not account["is_liability"]:
            _with_projected(conn, account["id"], result["assumptions"][-1])
        else:
            result["assumptions"][-1]["terms"] = _percent_terms(account["terms"])
    return result


def _goal_inflation(conn):
    """Goals follow the "today's money" setting."""
    saved = settings.get(conn)
    return saved["inflation"] / 100 if saved["real_terms"] else 0.0


@route("GET", "/api/targets")
def _list_targets(conn, query, body):
    return {"targets": targets.list(conn)}


@route("POST", "/api/targets")
def _create_target(conn, query, body):
    return {"id": targets.create(
        conn, body.get("name"), parse_pence(body.get("amount")), body.get("target_date"))}


@route("DELETE", "/api/targets/<id>")
def _delete_target(conn, query, body, id):
    targets.delete(conn, id)
    return {"ok": True}


@route("POST", "/api/targets/<id>/restore")
def _restore_target(conn, query, body, id):
    targets.restore(conn, id)
    return {"ok": True}


@route("GET", "/api/targets/<id>/status")
def _target_status(conn, query, body, id):
    return targets.status(conn, id, datetime.date.today().isoformat(), _goal_inflation(conn))


@route("GET", "/api/milestones")
def _milestones(conn, query, body):
    today = datetime.date.today().isoformat()
    return {"milestones": targets.milestones(conn, today, _goal_inflation(conn)),
            "months_to_retirement": retirement.months_to_retirement(conn, today)}
