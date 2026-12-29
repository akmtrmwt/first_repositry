import unittest
from unittest.mock import patch

from audit_timing import records, route_cost
from site_catalog import load_duel


class TimingTests(unittest.TestCase):
    def test_zero_after_click_and_skipped_draws(self):
        report = dict(rounds=[
            dict(index=1, char="谷", status="clicked", route_id="old", seconds=8.703),
            dict(index=2, char="負", status="late", route_id="current", left=8)],
            scores=["1字目「谷」 自分 0.00点、相手 91.00点", "2字目「負」 自分 0点",
                    "3字目「的」 自分 99.31点"])
        routes = {c: dict(route_id="current", estimated=8) for c in "谷負的"}
        a, b, c = records(report, routes)
        self.assertEqual((a["actual"], a["status"], a["estimated"]), (0, "clicked", None))
        self.assertEqual((b["actual"], b["status"], b["estimated"]), (0, "late", 8))
        self.assertEqual((c["actual"], c["status"]), (99.31, "unseen"))

    def test_raw_mouse_calls(self):
        cost = route_cost(dict(char="一", paths=[[[1, 1], [11, 1]]],
                               score=99, seconds=1, speed=570, points=6))
        self.assertEqual((cost["moves"], cost["mouse_calls"]), (6, 8))

    def test_stroke_boundary(self):
        row = dict(char="谷", speed=570, lines=80)
        with patch("site_catalog.load", return_value={"谷": row}):
            self.assertEqual(load_duel()["谷"], row)
            row["lines"] += 1
            with self.assertRaisesRegex(ValueError, "谷.*80"):
                load_duel()
