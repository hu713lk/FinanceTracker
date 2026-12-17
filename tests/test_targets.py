import unittest

from base import DbCase
from finance import accounts, api, assumptions, migrate, portfolio, targets

TODAY = "2026-12-17"


class TargetCase(DbCase):
    def hold(self, pence, monthly=0, name="A", kind="current_savings"):
        account = accounts.create_account(self.conn, name, kind, opening_pence=pence, date="2026-12-01")
        assumptions.set(self.conn, account, 0.0, monthly)
        return account

    def status(self, amount, date, **kwargs):
        target = targets.create(self.conn, "T", amount, date)
        return targets.status(self.conn, target, TODAY, **kwargs)


class StatusTests(TargetCase):
    def test_on_track(self):
        self.hold(600000, 25000)
        status = self.status(1000000, "2028-04-17")  # 16 months
        self.assertEqual(status, {"months_left": 16, "projected_pence": 1000000, "gap_pence": 0,
                                  "on_track": True, "required_extra_monthly_pence": 0, "reachable": True})

    def test_behind_and_how_much_more(self):
        self.hold(100, name="Small")
        big = self.hold(599900, 25000, name="Big")
        status = self.status(1000000, "2027-08-17")  # 8 months
        self.assertEqual((status["months_left"], status["gap_pence"], status["on_track"]), (8, 200000, False))
        extra = status["required_extra_monthly_pence"]
        self.assertEqual(extra, 25000)

        def end(amount):
            result = portfolio.project_portfolio(self.conn, 1, extra_monthly={big: amount})
            return result["months"][8]["net_pence"]

        self.assertGreaterEqual(end(extra), 1000000)
        self.assertLess(end(extra - 1), 1000000)

    def test_past_and_today(self):
        self.hold(100)
        for date in (TODAY, "2020-01-01"):
            self.assertEqual(self.status(200, date)["months_left"], 1)

    def test_already_met(self):
        self.hold(1000)
        self.assertEqual(self.status(500, "2027-01-01")["required_extra_monthly_pence"], 0)

    def test_impossible(self):
        self.hold(100)
        status = self.status(5_000_000_000, "2027-01-17")
        self.assertEqual((status["reachable"], status["required_extra_monthly_pence"]), (False, 100_000_000))

    def test_no_accounts(self):
        status = self.status(100, "2027-01-17")
        self.assertEqual((status["projected_pence"], status["reachable"]), (0, False))

    def test_far_future_stays_inside_sixty_years(self):
        self.hold(100)
        self.assertEqual(self.status(200, "2200-01-01")["projected_pence"], 100)

    def test_inflation_reduces_the_projection(self):
        self.hold(1000000)
        self.assertLess(self.status(1000000, "2036-12-17", inflation=0.025)["projected_pence"], 1000000)

    def test_bad_values(self):
        for name, amount, date in [("", 1, TODAY), ("A", 0, TODAY), ("A", -1, TODAY), ("A", 1, "soon")]:
            with self.subTest(name=name, amount=amount, date=date), self.assertRaises(ValueError):
                targets.create(self.conn, name, amount, date)


class MilestoneTests(TargetCase):
    def get(self):
        return targets.milestones(self.conn, TODAY)

    def test_last_reached_and_next_three(self):
        self.hold(600000, 100000)
        result = self.get()
        self.assertEqual([m["amount_pence"] for m in result], [500000, 1000000, 2500000, 5000000])
        self.assertEqual([m["reached"] for m in result], [True, False, False, False])
        self.assertEqual([m["months_to_reach"] for m in result], [0, 4, 19, 44])

    def test_negative_net_worth(self):
        self.hold(50000, name="Card", kind="credit_card")
        first = self.get()[0]
        self.assertEqual((first["amount_pence"], first["reached"], first["months_to_reach"]),
                         (100000, False, None))

    def test_no_accounts(self):
        self.assertEqual([(m["amount_pence"], m["months_to_reach"]) for m in self.get()],
                         [(100000, None), (500000, None), (1000000, None)])

    def test_everything_reached(self):
        self.hold(200_000_000)
        self.assertEqual([m["amount_pence"] for m in self.get()], [100_000_000])


class TargetRouteTests(TargetCase):
    def call(self, method, path, body=None):
        return api.dispatch(self.conn, method, path, {}, body or {})

    def test_lifecycle(self):
        self.hold(100)
        status, made = self.call("POST", "/api/targets",
                                 {"name": "House", "amount": "100k", "target_date": "2036-12-17"})
        self.assertEqual(status, 200)
        path = "/api/targets/%d" % made["id"]
        listed = self.call("GET", "/api/targets")[1]["targets"]
        self.assertEqual((listed[0]["name"], listed[0]["amount_pence"]), ("House", 10000000))
        self.assertIn("required_extra_monthly_pence", self.call("GET", path + "/status")[1])
        self.assertIn("milestones", self.call("GET", "/api/milestones")[1])
        self.assertEqual(self.call("DELETE", path)[0], 200)
        self.assertEqual(self.call("GET", "/api/targets")[1]["targets"], [])
        self.assertEqual(self.call("GET", path + "/status")[0], 404)
        self.assertEqual(self.call("GET", "/api/deleted")[1]["targets"][0]["name"], "House")
        self.assertEqual(self.call("POST", path + "/restore")[0], 200)
        self.assertEqual(len(self.call("GET", "/api/targets")[1]["targets"]), 1)
        self.call("DELETE", path)
        self.assertEqual(migrate.purge_deleted(self.conn, "2999-01-01"), 1)
        self.call("POST", "/api/targets", {"name": "B", "amount": "1", "target_date": "2030-01-01"})
        self.call("POST", "/api/reset", {"confirm": "RESET"})
        self.assertEqual(self.call("GET", "/api/targets")[1]["targets"], [])


if __name__ == "__main__":
    unittest.main()
