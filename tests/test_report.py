import datetime
import unittest
from unittest import mock

import server
from base import DbCase
from finance import accounts, api, holdings, notes, report, sample, targets
from helpers import ServerCase

TODAY = "2026-12-19"


class ReportCase(DbCase):
    def account(self, name, kind, *points):
        made = accounts.create_account(self.conn, name, kind)
        for date, pounds in points:
            accounts.set_balance(self.conn, made, date, pounds * 100)
        return made

    def build(self, start="2026-01-01", end="2026-06-30"):
        return report.build(self.conn, start, end, TODAY)


class BuildTests(ReportCase):
    def test_change_across_a_period(self):
        self.account("Bank", "current_savings", ("2025-12-01", 1000), ("2026-06-01", 1500), ("2026-09-01", 9))
        self.account("Card", "credit_card", ("2026-01-01", 200), ("2026-05-01", 50))
        data = self.build()
        self.assertEqual((data["net_start_pence"], data["net_end_pence"], data["change_pence"]),
                         (80000, 145000, 65000))
        self.assertEqual(data["change_percent"], 81.2)
        self.assertEqual(data["debt_reduced_pence"], 15000)
        self.assertEqual(data["by_type"], [
            {"type": "current_savings", "start_pence": 100000, "end_pence": 150000, "change_pence": 50000},
            {"type": "credit_card", "start_pence": 20000, "end_pence": 5000, "change_pence": -15000}])
        self.assertEqual([(m["name"], m["change_pence"]) for m in data["biggest_movers"]],
                         [("Bank", 50000), ("Card", 15000)])

    def test_net_worth_at_a_date(self):
        self.account("Bank", "current_savings", ("2026-02-01", 10))
        self.account("Loan", "loan", ("2026-03-01", 4))
        self.assertEqual(accounts.net_worth_at(self.conn, "2026-01-31"), {"net_pence": 0, "by_type": {}})
        self.assertEqual(accounts.net_worth_at(self.conn, "2026-03-01"),
                         {"net_pence": 600, "by_type": {"current_savings": 1000, "loan": 400}})

    def test_before_the_first_balance_and_empty(self):
        empty = self.build()
        self.assertEqual((empty["net_start_pence"], empty["net_end_pence"], empty["change_percent"],
                          empty["biggest_movers"], empty["by_type"]), (0, 0, None, [], []))
        self.account("Debt first", "loan", ("2026-03-01", 100))
        data = self.build()
        self.assertEqual((data["net_start_pence"], data["change_percent"], data["debt_reduced_pence"]),
                         (0, None, 0))

    def test_three_biggest_movers_by_size(self):
        for name, end in (("a", 110), ("b", 40), ("c", 130), ("d", 101), ("e", 100)):
            self.account(name, "current_savings", ("2026-01-01", 100), ("2026-02-01", end))
        self.assertEqual([m["name"] for m in self.build()["biggest_movers"]], ["b", "c", "a"])

    def test_investment_gain_is_price_change_on_what_is_held(self):
        isa = self.account("ISA", "stocks_isa")
        fund = holdings.create(self.conn, isa, "Fund", "fund", 10, 1)
        for date, price in (("2025-12-01", "5"), ("2026-03-01", "8"), ("2026-09-01", "99")):
            holdings.record_prices(self.conn, date, {fund: price})
        self.assertEqual(self.build()["investment_gain_pence"], 3000)
        self.assertEqual(self.build("2026-02-01", "2026-02-02")["investment_gain_pence"], 0)
        self.assertEqual(self.build("2025-01-01", "2026-06-30")["investment_gain_pence"], 3000)

    def test_bad_periods(self):
        for start, end in (("2026-02-01", "2026-01-01"), ("x", "2026-01-01"), (None, None)):
            with self.subTest(start=start), self.assertRaises(ValueError):
                self.build(start, end)

    def test_presets(self):
        self.assertEqual(report.preset(self.conn, "last_month", "2027-01-15"), ("2026-12-01", "2026-12-31"))
        self.assertEqual(report.preset(self.conn, "last_12_months", TODAY), ("2025-12-19", TODAY))
        self.assertEqual(report.preset(self.conn, "last_12_months", "2028-02-29")[0], "2027-02-28")
        self.assertEqual(report.preset(self.conn, "tax_year", TODAY), ("2026-04-06", TODAY))
        self.assertEqual(report.preset(self.conn, "tax_year", "2027-04-05")[0], "2026-04-06")
        self.assertEqual(report.preset(self.conn, "all_time", TODAY), (TODAY, TODAY))
        self.account("Bank", "current_savings", ("2024-03-02", 1))
        self.assertEqual(report.preset(self.conn, "all_time", TODAY), ("2024-03-02", TODAY))
        with self.assertRaises(ValueError):
            report.preset(self.conn, "yesterday", TODAY)


class RenderTests(ReportCase):
    def test_user_text_is_escaped_and_nothing_is_fetched(self):
        evil = "<script>alert(1)</script>"
        self.account(evil, "current_savings", ("2026-01-01", 1), ("2026-02-01", 2))
        notes.create(self.conn, '<img src="http://evil/x">', remind_on=TODAY)
        targets.create(self.conn, "<b>goal</b>", 100, "2030-01-01")
        page = report.render_html(self.build())
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", page)
        for raw in ("<script", "<img", "<b>goal", "<link", "@import", "url("):
            self.assertNotIn(raw, page)
        self.assertIn("@media print", page)
        self.assertTrue(page.startswith("<!doctype html>"))

    def test_says_when_the_period_starts_before_any_balance(self):
        self.account("Bank", "current_savings", ("2026-03-01", 5))
        self.assertIn("counts from £0", report.render_html(self.build()))
        self.assertNotIn("counts from £0", report.render_html(self.build("2026-03-01")))
        self.assertIs(self.build()["starts_empty"], True)

    def test_renders_a_full_and_an_empty_app(self):
        self.assertIn("No balances", report.render_html(self.build()))
        sample.load(self.conn, datetime.date.today().isoformat())
        today = datetime.date.today().isoformat()
        start, end = report.preset(self.conn, "last_12_months", today)
        page = report.render_html(report.build(self.conn, start, end, today))
        for text in ("Stocks and shares ISA", "Sample goal", "Mortgage"):
            self.assertIn(text, page)

    def test_api(self):
        def get(query):
            return api.dispatch(self.conn, "GET", "/api/report", query, {})

        self.assertEqual(get({"from": "2026-01-01", "to": "2026-02-01"})[1]["start"], "2026-01-01")
        self.assertEqual(get({"preset": "tax_year"})[0], 200)
        for bad in ({}, {"preset": "x"}, {"from": "2026-02-01", "to": "2026-01-01"}):
            self.assertEqual(get(bad)[0], 400, bad)


class ServerReportTests(ServerCase):
    def test_page(self):
        status, headers, raw = self.request("/report?preset=all_time")
        self.assertEqual(status, 200)
        self.assertTrue(headers["Content-Type"].startswith("text/html"))
        self.assertIn("default-src 'none'", headers["Content-Security-Policy"])
        self.assertIn(b"Net worth", raw)
        self.assertEqual(self.request("/report?from=2026-02-01&to=2026-01-01")[0], 400)
        self.assertEqual(self.request("/report", headers={"Host": "evil.example"})[0], 403)

    def test_open_in_browser_only_opens_the_report_here(self):
        with mock.patch.object(server.webbrowser, "open", return_value=True) as opened:
            for bad in ("http://evil", "//evil", "/api/backups", "/reportx", "/report/../api/backups",
                        "/report?x=http://evil", "/report#x", "/report\n", 5, None):
                with self.subTest(path=bad):
                    self.assertEqual(self.json("/api/open-in-browser", "POST", {"path": bad})[0], 400)
            opened.assert_not_called()
            path = "/report?from=2026-01-01&to=2026-02-01"
            self.assertEqual(self.json("/api/open-in-browser", "POST", {"path": path})[0], 200)
            opened.assert_called_once_with(self.base + path)
        with mock.patch.object(server.webbrowser, "open", return_value=False):
            self.assertEqual(self.json("/api/open-in-browser", "POST", {"path": "/report"})[0], 400)


if __name__ == "__main__":
    unittest.main()
