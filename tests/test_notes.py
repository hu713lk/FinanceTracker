import unittest

from base import DbCase
from finance import accounts, api, csvio, isa, migrate, notes, reminders

TODAY = "2026-12-19"


class NotesCase(DbCase):
    def setUp(self):
        super().setUp()
        self.isa = accounts.create_account(self.conn, "ISA", "cash_isa")
        self.bank = accounts.create_account(self.conn, "Bank", "current_savings")

    def due(self, today=TODAY, kind="note"):
        return [r for r in reminders.upcoming(self.conn, today) if r["kind"] == kind]


class NoteTests(NotesCase):
    def test_overdue_due_and_later(self):
        notes.create(self.conn, "far", remind_on="2027-02-02")
        notes.create(self.conn, "soon", self.bank, "2027-01-18")
        notes.create(self.conn, "late", remind_on="2026-12-18")
        notes.create(self.conn, "no date")
        self.assertEqual([(r["text"], r["days_until"], r["account_id"]) for r in self.due()],
                         [("late", -1, None), ("soon", 30, self.bank)])

    def test_done_and_deleted_do_not_remind(self):
        done = notes.create(self.conn, "done", remind_on=TODAY)
        gone = notes.create(self.conn, "gone", remind_on=TODAY)
        notes.create(self.conn, "orphan", self.bank, TODAY)
        notes.set_done(self.conn, done, True)
        notes.delete(self.conn, gone)
        accounts.delete_account(self.conn, self.bank)
        self.assertEqual(self.due(), [])
        self.assertEqual([n["text"] for n in notes.list(self.conn)], ["done"])
        notes.set_done(self.conn, done, False)
        notes.restore(self.conn, gone)
        self.assertEqual(len(self.due()), 2)

    def test_list_by_account_and_validation(self):
        notes.create(self.conn, "  mine  ", self.bank)
        notes.create(self.conn, "x" * 500, self.isa)
        self.assertEqual([n["text"] for n in notes.list(self.conn, self.bank)], ["mine"])
        for args in (("x" * 501,), ("  ",), (5,), ("ok", None, "tomorrow")):
            with self.subTest(args=args), self.assertRaises(ValueError):
                notes.create(self.conn, *args)

    def test_purge_and_reset(self):
        note = notes.create(self.conn, "old")
        notes.delete(self.conn, note, today="2026-01-01")
        notes.create(self.conn, "keep")
        self.assertEqual(migrate.purge_deleted(self.conn, TODAY), 1)
        csvio.reset(self.conn)
        self.assertEqual(notes.list(self.conn), [])


class ReminderTests(NotesCase):
    def test_isa_year_end(self):
        isa.add_contribution(self.conn, self.isa, "2026-05-01", 500_000)
        reminder = self.due("2027-02-01", "isa_year_end")[0]
        self.assertEqual((reminder["date"], reminder["days_until"]), ("2027-04-05", 63))
        self.assertIn("\u00a315,000.00", reminder["text"])
        self.assertEqual(self.due("2026-06-01", "isa_year_end"), [])
        self.assertEqual(self.due("2027-01-31", "isa_year_end"), [])
        self.assertEqual(self.due("2027-04-20", "isa_year_end"), [])
        self.assertEqual(len(self.due("2027-04-05", "isa_year_end")), 1)

    def test_no_reminder_without_an_isa_or_with_the_allowance_used(self):
        isa.add_contribution(self.conn, self.isa, "2026-05-01", 2_000_000)
        self.assertEqual(self.due("2027-03-01", "isa_year_end"), [])
        accounts.delete_account(self.conn, self.isa)
        self.assertEqual(self.due("2027-03-01", "isa_year_end"), [])

    def test_checkin_due_after_28_days_and_sorted_by_date(self):
        accounts.set_balance(self.conn, self.bank, "2026-11-20", 1)
        self.assertEqual(self.due("2026-12-18", "checkin_due"), [])
        reminder = self.due("2026-12-20", "checkin_due")[0]
        self.assertEqual((reminder["date"], reminder["days_until"]), ("2026-12-18", -2))
        notes.create(self.conn, "earlier", remind_on="2026-12-01")
        self.assertEqual([r["kind"] for r in reminders.upcoming(self.conn, TODAY)], ["note", "checkin_due"])

    def test_routes(self):
        def call(method, path, body=None, query=None):
            return api.dispatch(self.conn, method, path, query or {}, body or {})

        status, made = call("POST", "/api/notes", {"text": "Fix ends", "account_id": self.bank,
                                                   "remind_on": "2026-01-01"})
        self.assertEqual(status, 200)
        path = "/api/notes/%d" % made["id"]
        self.assertEqual(len(call("GET", "/api/notes", query={"account_id": str(self.bank)})[1]["notes"]), 1)
        self.assertTrue(any(r["kind"] == "note" for r in call("GET", "/api/reminders")[1]["reminders"]))
        self.assertEqual(call("PUT", path, {"done": "yes"})[0], 400)
        self.assertEqual(call("PUT", path, {"done": True})[0], 200)
        self.assertEqual(call("DELETE", path)[0], 200)
        self.assertEqual(call("GET", "/api/deleted")[1]["notes"][0]["name"], "Fix ends")
        self.assertEqual(call("POST", path + "/restore")[0], 200)
        self.assertEqual(call("POST", "/api/notes", {"text": "x" * 501})[0], 400)
        self.assertEqual(call("DELETE", "/api/notes/999")[0], 404)


if __name__ == "__main__":
    unittest.main()
