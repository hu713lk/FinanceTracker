import json
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing

import jsrun
from base import DbCase
from finance import accounts, api, card_payments, db, debt


class NextDueTests(unittest.TestCase):
    def test_the_first_due_date_on_or_after_tracking_began(self):
        for day, start, expected in ((14, "2026-12-27", "2027-01-14"), (27, "2026-12-27", "2026-12-27"),
                                     (30, "2026-12-27", "2026-12-30"), (31, "2027-02-01", "2027-02-28"),
                                     (31, "2028-02-01", "2028-02-29"), (31, "2027-04-30", "2027-04-30")):
            with self.subTest(day=day, start=start):
                self.assertEqual(card_payments.next_due(day, start), expected)

    def test_a_paid_month_moves_to_the_next(self):
        self.assertEqual(card_payments.next_due(31, "2026-01-01", "2027-01"), "2027-02-28")
        self.assertEqual(card_payments.next_due(14, "2026-01-01", "2026-12"), "2027-01-14")


class CardCase(DbCase):
    def setUp(self):
        super().setUp()
        self.card = self.make("Card")

    def make(self, name, kind="credit_card"):
        return accounts.create_account(self.conn, name, kind)

    def save(self, day, today="2026-12-01", card=None, apr=0.2):
        debt.set_terms(self.conn, card or self.card, apr, 120_00, due_day=day, today=today)

    def due(self, today):
        return [(p["name"], p["date"], p["days_until"]) for p in card_payments.upcoming(self.conn, today)]


class UpcomingTests(CardCase):
    def test_counts_down_then_stays_overdue_until_paid(self):
        self.save(14)
        self.assertEqual(card_payments.upcoming(self.conn, "2026-12-13"), [
            {"account_id": self.card, "name": "Card", "date": "2026-12-14", "days_until": 1,
             "payment_pence": 120_00}])
        self.assertEqual(self.due("2027-01-20"), [("Card", "2026-12-14", -37)])
        card_payments.mark_paid(self.conn, self.card, "2026-12-14")
        self.assertEqual(self.due("2027-01-20"), [("Card", "2027-01-14", -6)])
        card_payments.mark_paid(self.conn, self.card, "2027-01-14")
        self.assertEqual(self.due("2027-01-20"), [("Card", "2027-02-14", 25)])

    def test_paying_early_and_twice_moves_on_one_month_only(self):
        self.save(2, today="2026-12-27")
        for _ in range(2):
            card_payments.mark_paid(self.conn, self.card, "2027-01-02")
        self.assertEqual(self.due("2026-12-28"), [("Card", "2027-02-02", 36)])

    def test_undo_brings_the_payment_back_once(self):
        self.save(14)
        card_payments.mark_paid(self.conn, self.card, "2026-12-14")
        card_payments.mark_paid(self.conn, self.card, "2027-01-14")
        for _ in range(2):
            card_payments.undo_paid(self.conn, self.card, "2027-01-14")
        self.assertEqual(self.due("2027-01-01"), [("Card", "2027-01-14", 13)])

    def test_only_the_payment_on_screen_can_be_marked(self):
        with self.assertRaises(ValueError):
            card_payments.mark_paid(self.conn, self.card, "2026-12-14")
        self.save(14)
        for date in ("2027-01-14", "2026-12-15", "x", None):
            with self.subTest(date=date), self.assertRaises(ValueError):
                card_payments.mark_paid(self.conn, self.card, date)

    def test_saving_terms_again_keeps_what_was_paid(self):
        self.save(14)
        card_payments.mark_paid(self.conn, self.card, "2026-12-14")
        self.save(14, today="2026-12-15", apr=0.3)
        self.assertEqual(self.due("2026-12-15"), [("Card", "2027-01-14", 30)])
        self.save(20, today="2026-12-15")
        self.assertEqual(self.due("2026-12-15"), [("Card", "2027-01-20", 36)])

    def test_clearing_the_day_stops_and_starts_afresh(self):
        self.save(14)
        self.save(None)
        self.assertEqual(self.due("2026-12-01"), [])
        self.save(14, today="2027-03-20")
        self.assertEqual(self.due("2027-03-20"), [("Card", "2027-04-14", 25)])

    def test_soonest_first_and_only_live_cards(self):
        self.save(20)
        other = self.make("Another")
        self.save(5, card=other)
        self.assertEqual([p[0] for p in self.due("2026-12-01")], ["Another", "Card"])
        accounts.delete_account(self.conn, other)
        self.assertEqual([p[0] for p in self.due("2026-12-01")], ["Card"])

    def test_bad_days(self):
        for day in (0, 32, -1, 1.5, "14", True):
            with self.subTest(day=day), self.assertRaises(ValueError):
                self.save(day)
        with self.assertRaises(ValueError):
            self.save(14, card=self.make("Loan", "loan"))


class OverlapTests(unittest.TestCase):
    """The server answers requests in threads, each with its own connection."""

    def overlap(self, action):
        """Runs action while another tab marks January paid just after action has read the row."""
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "finance.db")
            with closing(db.open_database(path)) as conn, closing(db.connect(path)) as other:
                card = accounts.create_account(conn, "Card", "credit_card")
                debt.set_terms(conn, card, 0.2, 0, due_day=14, today="2026-12-01")
                card_payments.mark_paid(conn, card, "2026-12-14")
                other.execute("PRAGMA busy_timeout = 0")
                outcome = []

                def meanwhile(statement):
                    # Seen as the write starts, so the row has been read by now.
                    if not outcome and statement.startswith(("UPDATE debt_terms", "INSERT OR REPLACE INTO debt_terms")):
                        try:
                            with other:
                                other.execute("UPDATE debt_terms SET paid_month = '2027-01'")
                            outcome.append("paid")
                        except sqlite3.OperationalError:
                            outcome.append("made to wait")
                conn.set_trace_callback(meanwhile)
                action(conn, card)
                conn.set_trace_callback(None)
                self.assertEqual(outcome, ["made to wait"])

    def test_saving_terms_cannot_overwrite_a_payment(self):
        self.overlap(lambda conn, card: debt.set_terms(conn, card, 0.3, 0, due_day=14))

    def test_undo_cannot_overwrite_a_payment(self):
        self.overlap(lambda conn, card: card_payments.undo_paid(conn, card, "2026-12-14"))

    def test_paid_cannot_overwrite_another_change(self):
        self.overlap(lambda conn, card: card_payments.mark_paid(conn, card, "2027-01-14"))


class RouteTests(CardCase):
    def call(self, method, path, body=None):
        return api.dispatch(self.conn, method, path, {}, body or {})

    def test_terms_saved_without_a_due_day_field_keep_it(self):
        self.save(14)
        card_payments.mark_paid(self.conn, self.card, "2026-12-14")
        path = "/api/accounts/%d/terms" % self.card
        self.assertEqual(self.call("PUT", path, {"apr": 25, "monthly_payment": "90"})[0], 200)
        self.assertEqual(self.due("2026-12-15"), [("Card", "2027-01-14", 30)])
        self.assertEqual(self.call("PUT", path, {"apr": 25, "monthly_payment": "90", "due_day": None})[0], 200)
        self.assertEqual(self.due("2026-12-15"), [])

    def test_routes(self):
        path = "/api/accounts/%d" % self.card
        body = {"apr": 22.9, "monthly_payment": "120", "due_day": 14}
        self.assertEqual(self.call("PUT", path + "/terms", body)[0], 200)
        self.assertEqual(self.call("GET", path + "/terms")[1]["terms"]["due_day"], 14)
        first = self.call("GET", "/api/card-payments")[1]["payments"][0]["date"]
        self.assertEqual(self.call("POST", path + "/card-paid", {"date": first})[0], 200)
        self.assertGreater(self.call("GET", "/api/card-payments")[1]["payments"][0]["date"], first)
        self.assertEqual(self.call("POST", path + "/card-paid/undo", {"date": first})[0], 200)
        self.assertEqual(self.call("GET", "/api/card-payments")[1]["payments"][0]["date"], first)
        self.assertEqual(self.call("POST", path + "/card-paid")[0], 400)
        self.assertEqual(self.call("POST", "/api/accounts/999/card-paid", {"date": first})[0], 404)
        self.assertEqual(self.call("PUT", path + "/terms", dict(body, due_day="14"))[0], 400)


@unittest.skipUnless(jsrun.NODE, "Node is not installed")
class WordingTests(unittest.TestCase):
    def test_wording(self):
        days = [18, 1, 0, -1, -3]
        self.assertEqual(jsrun.run("card-payments.js", "%s.map(dueWords)" % json.dumps(days)),
                         ["18 days", "Tomorrow", "Today", "1 day overdue", "3 days overdue"])
        self.assertEqual(jsrun.run("card-payments.js", "longDate('2027-01-14')"), "Thursday 14 January 2027")


if __name__ == "__main__":
    unittest.main()
