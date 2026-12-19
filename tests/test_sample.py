import datetime
import unittest

from base import DbCase
from finance import accounts, allocation, api, csvio, isa, notes, portfolio, pots, retirement, sample, targets

TODAY = datetime.date.today().isoformat()
MESSAGE = "Sample data can only be loaded into an empty app"


class SampleTests(DbCase):
    def dump(self):
        return list(self.conn.iterdump())

    def call(self, method, path, body=None):
        return api.dispatch(self.conn, method, path, {}, body or {})

    def test_load_makes_a_believable_year(self):
        self.assertFalse(sample.is_active(self.conn))
        sample.load(self.conn, TODAY)
        self.assertTrue(sample.is_active(self.conn))
        self.assertGreater(accounts.net_worth(self.conn)["net_pence"], 0)
        history = accounts.net_worth_history(self.conn)
        self.assertEqual(len(history), 12)
        self.assertEqual(history[-1]["date"], TODAY)
        self.assertGreater(history[-1]["net_pence"], history[0]["net_pence"])
        used = isa.isa_summary(self.conn, isa.tax_year_label(TODAY))
        self.assertGreater(used["used_pence"], 0)
        self.assertLess(used["used_pence"], used["allowance_pence"])
        kinds = sorted(a["type"] for a in accounts.list_accounts(self.conn))
        self.assertEqual(kinds, sorted(["current_savings", "cash_isa", "stocks_isa", "pension",
                                        "credit_card", "mortgage", "property"]))
        self.assertEqual((len(pots.list_pots(self.conn, TODAY)), len(targets.list(self.conn)),
                          len(notes.list(self.conn))), (1, 1, 1))
        self.assertEqual(len(self.call("GET", "/api/recurring")[1]["rules"]), 1)
        self.assertTrue(portfolio.project_portfolio(self.conn, 10)["months"])
        retirement.run(self.conn, TODAY, 0.025)
        self.assertTrue(allocation.summarise(self.conn)["classes"])
        for path in ("/api/networth", "/api/checkin", "/api/holdings/summary", "/api/reminders",
                     "/api/allocation", "/api/isa", "/api/pension", "/api/retirement"):
            self.assertEqual(self.call("GET", path)[0], 200, path)

    def test_some_isa_allowance_is_used_even_as_a_tax_year_starts(self):
        for day in ("2026-04-06", "2026-04-30", "2026-03-31"):
            with self.subTest(day=day):
                csvio.reset(self.conn)
                sample.load(self.conn, day)
                used = isa.isa_summary(self.conn, isa.tax_year_label(day))["used_pence"]
                self.assertTrue(0 < used < 2_000_000, used)

    def test_loading_on_top_of_anything_of_yours_changes_nothing(self):
        def real():
            accounts.create_account(self.conn, "Mine", "current_savings")

        def deleted_account():
            accounts.delete_account(self.conn, accounts.create_account(self.conn, "Old", "pension"))

        def only_a_goal():
            targets.create(self.conn, "Goal", 100, "2030-01-01")

        def only_a_note():
            notes.create(self.conn, "remember")

        def only_a_plan():
            retirement.set_plan(self.conn, "1990-01-01", 67, 100)

        for make in (real, deleted_account, only_a_goal, only_a_note, only_a_plan):
            with self.subTest(make.__name__):
                csvio.reset(self.conn)
                make()
                before = self.dump()
                with self.assertRaisesRegex(ValueError, MESSAGE):
                    sample.load(self.conn, TODAY)
                self.assertEqual(self.dump(), before)

    def test_loading_twice_is_refused(self):
        sample.load(self.conn, TODAY)
        with self.assertRaisesRegex(ValueError, MESSAGE):
            sample.load(self.conn, TODAY)

    def test_exit_removes_everything_and_clears_the_flag(self):
        sample.load(self.conn, TODAY)
        sample.exit(self.conn)
        self.assertFalse(sample.is_active(self.conn))
        for table in ("accounts", "snapshots", "contributions", "pots", "targets", "notes", "recurring",
                      "holdings", "holding_prices", "debt_terms", "pension_terms", "property_links"):
            self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM %s" % table).fetchone()[0], 0, table)

    def test_exit_when_not_in_sample_mode_deletes_nothing(self):
        accounts.create_account(self.conn, "Mine", "current_savings")
        before = self.dump()
        with self.assertRaises(ValueError):
            sample.exit(self.conn)
        self.assertEqual(self.dump(), before)

    def test_a_failed_load_leaves_an_empty_app(self):
        from unittest import mock
        with mock.patch.object(sample.targets, "create", side_effect=RuntimeError("disk full")):
            with self.assertRaises(RuntimeError):
                sample.load(self.conn, TODAY)
        self.assertEqual(accounts.list_accounts(self.conn), [])
        self.assertFalse(sample.is_active(self.conn))

    def test_routes_settings_and_reset(self):
        self.assertIs(self.call("GET", "/api/settings")[1]["sample_mode"], False)
        self.assertEqual(self.call("PUT", "/api/settings", {"sample_mode": True})[0], 400)
        self.assertEqual(self.call("POST", "/api/sample/exit")[0], 400)
        self.assertEqual(self.call("POST", "/api/sample/load")[0], 200)
        self.assertIs(self.call("GET", "/api/settings")[1]["sample_mode"], True)
        self.call("POST", "/api/reset", {"confirm": "RESET"})
        self.assertIs(self.call("GET", "/api/settings")[1]["sample_mode"], False)
        self.call("POST", "/api/sample/load")
        self.assertEqual(self.call("POST", "/api/sample/exit")[0], 200)
        self.assertEqual(accounts.list_accounts(self.conn), [])


if __name__ == "__main__":
    unittest.main()
