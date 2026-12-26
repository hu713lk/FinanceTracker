import datetime
import unittest

from base import DbCase
from finance import accounts, api, assumptions, csvio, retirement, sample, scenarios, settings
from finance.validate import NotFound

TODAY = datetime.date.today().isoformat()


def born(years):
    today = datetime.date.today()
    return datetime.date(today.year - years, today.month, min(today.day, 28)).isoformat()


class ScenarioTests(DbCase):
    def setUp(self):
        super().setUp()
        settings.update(self.conn, {"inflation": 0})
        self.pot = accounts.create_account(self.conn, "ISA", "stocks_isa", opening_pence=12_000_000, date=TODAY)
        assumptions.set(self.conn, self.pot, 0.0, 10_000)
        self.plan()

    def plan(self, **changes):
        retirement.set_plan(self.conn, **dict(dict(date_of_birth=born(50), retire_age=60,
                                                   annual_spending_pence=1_200_000, plan_to_age=75), **changes))

    def only(self):
        [found] = scenarios.compare(self.conn, TODAY)["scenarios"]
        return found

    def test_needs_a_plan(self):
        self.conn.execute("DELETE FROM settings WHERE key = 'retirement_plan'")
        self.assertEqual(scenarios.compare(self.conn, TODAY), {"configured": False})
        with self.assertRaises(ValueError):
            scenarios.create(self.conn, "Early", 55)

    def test_the_plan_matches_the_retirement_page(self):
        shown = retirement.run(self.conn, TODAY, 0.0)
        current = scenarios.compare(self.conn, TODAY)["current"]
        for key in ("months_to_retirement", "depleted_age", "tax_today_pence", "lasts_to_plan_age"):
            self.assertEqual(current[key], shown[key], key)
        self.assertEqual(current["left_today_pence"], shown["series"][-1]["balance_today_pence"])
        self.assertNotIn("ahead", shown)

    def test_a_scenario_matches_the_plan_it_describes(self):
        scenarios.create(self.conn, "Early", 55, 900_000)
        found = self.only()["outcome"]
        self.plan(retire_age=55, annual_spending_pence=900_000)
        now = scenarios.compare(self.conn, TODAY)["current"]
        self.assertEqual(found, now)
        # By hand: 120,000 + 100 a month until 55, then 750 a month.
        months = found["months_to_retirement"]
        self.assertAlmostEqual(months, 60, delta=1)
        self.assertEqual(found["pot_at_retirement_today_pence"], 12_000_000 + 10_000 * months)
        self.assertAlmostEqual(found["depleted_age"], 55 + (120_000 + 100 * months) / 9_000, delta=0.2)
        self.assertEqual(found["left_today_pence"], 0)

    def test_extra_saving_and_growth(self):
        scenarios.create(self.conn, "More", extra_monthly_pence=20_000, account_id=self.pot)
        data = scenarios.compare(self.conn, TODAY)
        months = data["current"]["months_to_retirement"]
        found = data["scenarios"][0]
        self.assertEqual(found["outcome"]["pot_at_retirement_today_pence"],
                         data["current"]["pot_at_retirement_today_pence"] + 20_000 * months)
        self.assertEqual(found["settings"]["account_name"], "ISA")
        scenarios.update(self.conn, found["settings"]["id"], "Growth", rate_shift=2)
        found = self.only()
        self.assertEqual((found["settings"]["name"], found["settings"]["account_id"]), ("Growth", None))
        self.assertGreater(found["outcome"]["pot_at_retirement_today_pence"],
                           data["current"]["pot_at_retirement_today_pence"])

    def test_points_run_from_today_to_the_end_of_the_plan(self):
        points = scenarios.compare(self.conn, TODAY)["current"]["points"]
        self.assertEqual(points[0]["balance_today_pence"], 12_000_000)
        self.assertAlmostEqual(points[0]["age"], 50, delta=0.1)
        self.assertEqual(points[-1]["age"], 75)
        self.assertEqual(len({p["age"] for p in points}), len(points))

    def test_changes_nothing_else(self):
        before = api.dispatch(self.conn, "GET", "/api/portfolio", {"years": "20"}, {})[1]
        scenarios.create(self.conn, "Early", 55, 900_000, 20_000, self.pot, -1)
        self.assertEqual(api.dispatch(self.conn, "GET", "/api/portfolio", {"years": "20"}, {})[1], before)

    def test_follows_the_plan(self):
        scenarios.create(self.conn, "Spend less", annual_spending_pence=600_000)
        self.plan(retire_age=58)
        self.assertEqual(self.only()["outcome"]["retire_age"], 58)

    def test_what_no_longer_fits_is_explained(self):
        scenarios.create(self.conn, "Late", 70)
        self.plan(plan_to_age=68)
        found = self.only()
        self.assertIsNone(found["outcome"])
        self.assertIn("68", found["problem"])
        self.plan()
        scenarios.update(self.conn, 1, "More", extra_monthly_pence=100, account_id=self.pot)
        accounts.delete_account(self.conn, self.pot)
        self.assertIn("no longer there", self.only()["problem"])

    def test_validation(self):
        home = accounts.create_account(self.conn, "Home", "property", opening_pence=1, date=TODAY)
        for bad in (dict(name=" ", retire_age=55), dict(name="x"), dict(name="x", retire_age=39),
                    dict(name="x", retire_age=75), dict(name="x", retire_age=55.5), dict(name="x", retire_age=True),
                    dict(name="x", annual_spending_pence=-1), dict(name="x", extra_monthly_pence=-1),
                    dict(name="x", extra_monthly_pence=1), dict(name="x", extra_monthly_pence=1, account_id=home),
                    dict(name="x", rate_shift=11), dict(name="x", rate_shift=float("nan")),
                    dict(name="x", rate_shift=True)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                scenarios.create(self.conn, **bad)
        self.assertEqual(scenarios.compare(self.conn, TODAY)["scenarios"], [])

    def test_delete_restore_and_the_limit(self):
        ids = [scenarios.create(self.conn, "S%d" % n, 55 + n) for n in range(scenarios.MOST)]
        with self.assertRaises(ValueError):
            scenarios.create(self.conn, "Too many", 55)
        scenarios.delete(self.conn, ids[1])
        with self.assertRaises(NotFound):
            scenarios.delete(self.conn, ids[1])
        scenarios.restore(self.conn, ids[1])
        names = [s["settings"]["name"] for s in scenarios.compare(self.conn, TODAY)["scenarios"]]
        self.assertEqual(names, ["S0", "S1", "S2", "S3"])
        scenarios.delete(self.conn, ids[0])
        self.assertNotIn(scenarios.create(self.conn, "New", 60), ids)
        with self.assertRaises(ValueError):
            scenarios.restore(self.conn, ids[0])

    def test_old_deletions_are_dropped(self):
        for n in range(8):
            scenarios.delete(self.conn, scenarios.create(self.conn, "S%d" % n, 55))
        self.assertEqual([e["name"] for e in scenarios._load(self.conn)], ["S4", "S5", "S6", "S7"])

    def test_api(self):
        def call(method, path, **body):
            return api.dispatch(self.conn, method, path, {}, body)
        self.assertEqual(call("POST", "/api/scenarios", name="Early", retire_age=55, spending="", extra_monthly="",
                              account_id=str(self.pot), rate_shift=0), (200, {"id": 1}))
        self.assertEqual(call("PUT", "/api/scenarios/1", name="Frugal", retire_age=None, spending="9k",
                              extra_monthly="1.2k", account_id=str(self.pot), rate_shift=-0.5)[0], 200)
        [found] = call("GET", "/api/scenarios")[1]["scenarios"]
        self.assertEqual(found["settings"], {
            "id": 1, "name": "Frugal", "retire_age": None, "annual_spending_pence": 900_000,
            "extra_monthly_pence": 120_000, "account_id": self.pot, "account_name": "ISA", "rate_shift": -0.5})
        self.assertEqual(call("DELETE", "/api/scenarios/1")[0], 200)
        self.assertEqual(call("DELETE", "/api/scenarios/1")[0], 404)
        self.assertEqual(call("POST", "/api/scenarios/1/restore")[0], 200)
        self.assertEqual(call("POST", "/api/scenarios", name="x", retire_age="55")[0], 400)

    def test_reset_and_sample_data(self):
        scenarios.create(self.conn, "Early", 55)
        csvio.reset(self.conn)
        self.assertEqual(scenarios._load(self.conn), [])
        scenarios._store(self.conn, [{"id": 1, "deleted": False}])
        with self.assertRaises(ValueError):
            sample.load(self.conn, TODAY)


if __name__ == "__main__":
    unittest.main()
