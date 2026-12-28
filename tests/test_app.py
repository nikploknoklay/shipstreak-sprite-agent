import os
import sys
import tempfile
import unittest
from datetime import date

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["SHIPSTREAK_DATA"] = os.path.join(tempfile.mkdtemp(), "tasks.json")

import app  # noqa: E402

TODAY = date(2026, 12, 28)


def task(name, checkins, deadline=None):
    return {"id": name, "name": name, "emoji": "⭐", "deadline": deadline,
            "prize": "glory", "checkins": checkins}


class StreakTests(unittest.TestCase):
    def test_streak_ending_today(self):
        self.assertEqual(app.streak_of(
            ["2026-12-26", "2026-12-27", "2026-12-28"], TODAY), 3)

    def test_streak_alive_from_yesterday(self):
        self.assertEqual(app.streak_of(["2026-12-26", "2026-12-27"], TODAY), 2)

    def test_streak_broken(self):
        self.assertEqual(app.streak_of(["2026-12-20"], TODAY), 0)

    def test_bad_dates_ignored(self):
        self.assertEqual(app.streak_of(["nope", "2026-12-28"], TODAY), 1)


class RankingTests(unittest.TestCase):
    def test_at_risk_longest_streak_first_done_last(self):
        tasks = [
            task("done", ["2026-12-28"]),
            task("short-risk", ["2026-12-27"]),
            task("long-risk", ["2026-12-25", "2026-12-26", "2026-12-27"]),
        ]
        plan = app.rank_plan(tasks, TODAY)
        self.assertEqual([t["name"] for t in plan],
                         ["long-risk", "short-risk", "done"])

    def test_nearest_deadline_breaks_ties(self):
        tasks = [
            task("later", [], deadline="2027-01-20"),
            task("sooner", [], deadline="2027-01-01"),
        ]
        plan = app.rank_plan(tasks, TODAY)
        self.assertEqual(plan[0]["name"], "sooner")
        self.assertEqual(plan[0]["days_left"], 4)

    def test_enrich_flags(self):
        enriched = app.enrich(task("x", ["2026-12-28"]), TODAY)
        self.assertTrue(enriched["done_today"])
        self.assertFalse(enriched["at_risk"])


class IdeaTests(unittest.TestCase):
    def test_ship_idea_uses_language_and_opportunity(self):
        idea = app.ship_idea(
            [{"language": "Go"}],
            [{"full_name": "someone/hackathon-agent"}])
        self.assertIn("Go", idea)
        self.assertIn("someone/hackathon-agent", idea)

    def test_ship_idea_fallback(self):
        self.assertIn("Python", app.ship_idea([], []))


if __name__ == "__main__":
    unittest.main()
