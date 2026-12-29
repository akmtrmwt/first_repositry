import unittest
from unittest.mock import Mock, patch

import numpy as np

from perfect_routes import optimize_cause, optimize_cells, complexity, optimal_box, priority, select
from site_catalog import WINDOWS_CATALOG, load


class PerfectRouteTests(unittest.TestCase):
    def test_goal_skips_existing_and_stops_generator(self):
        row = {"score": 99.5, "char": "米", "paths": []}
        self.assertIs(select(None, row, None, None), row)

        def candidates():
            yield [[[10, 10], [15, 15]]]
            self.fail("searched after reaching 99.50")

        with patch("perfect_routes.accept", return_value=row), patch(
                "perfect_routes.mismatch", side_effect=[6, 4]):
            result = select(None, dict(row, score=99.4), {"pixels": np.zeros(128**2)}, candidates())
            self.assertIs(result, row)

    def test_rejects_worse_match_even_at_goal(self):
        row = {"score": 99.3, "char": "末", "paths": []}
        with patch("perfect_routes.accept", return_value=dict(row, score=99.7)), patch(
                "perfect_routes.mismatch", side_effect=[3, 4]):
            result = select(None, row, {"pixels": np.zeros(128**2)}, [[[[10, 10], [15, 15]]]])
            self.assertIs(result, row)

    def test_cell_search_uses_full_score_and_stops_at_goal(self):
        handle = Mock()
        row = {"char": "交", "paths": [], "score": 98.63}
        improved = dict(row, score=99.50)
        with patch("perfect_routes.accept", side_effect=[row, improved]):
            self.assertIs(optimize_cells(handle, row), improved)
        self.assertEqual(handle.evaluate.call_count, 2)
        self.assertTrue(handle.evaluate.call_args.args[1]["cells"])
        self.assertIs(optimize_cells(None, improved), improved)

    def test_timed_grid_retry_uses_fresh_seeds(self):
        handle = Mock()
        row = {"char": "巻", "score": 98.04, "paths": []}
        with patch("perfect_routes.accept", return_value=row):
            self.assertIs(optimize_cells(handle, row, 99, budget=True), row)
        options = [call.args[1] for call in handle.evaluate.call_args_list]
        self.assertEqual([o["variant"] for o in options], list(range(61, 71)) + [91])
        self.assertTrue(options[-1]["plateau"])
        self.assertEqual(options[-1]["rounds"], 1000)
        self.assertTrue(all(o["budget"] and o["goal"] == .99 for o in options))

    def test_cause_switches_on_full_measurement(self):
        handle = Mock()
        row = {"char": "島", "score": 98.99, "paths": []}
        goal = dict(row, score=99.0)
        branches = iter(["agreement", "layout"])

        def score(handle, char, paths, report):
            report["branch"] = next(branches)

        with patch("perfect_routes.measure", side_effect=score), patch(
                "perfect_routes.accept", side_effect=[row, goal]):
            self.assertIs(optimize_cause(handle, row), goal)
        self.assertEqual([c.args[1]["cause"] for c in handle.evaluate.call_args_list],
                         ["agreement", "layout"])
        self.assertIs(optimize_cause(None, goal), goal)

    def test_order(self):
        mask = np.eye(128, dtype=bool)
        bar = np.zeros_like(mask)
        bar[64, :] = True
        self.assertLess(complexity(bar), complexity(mask))
        self.assertEqual(priority({"米": (10, 700), "心": (200, 450), "上": (80, 220)}),
                         ["米", "上", "心"])
        self.assertEqual(optimal_box([168, 159]), [186, 176])

    def test_catalog(self):
        rows = load(WINDOWS_CATALOG)
        self.assertGreaterEqual(rows["未"]["score"], 99.35)
        for c in "上工亡七干中":
            self.assertEqual(rows[c]["score"], 99.95)
