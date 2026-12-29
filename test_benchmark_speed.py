import unittest

from benchmark_speed import compare_points
from optimize_ki import SIDE


class SpeedTests(unittest.TestCase):
    def test_timing_does_not_change_positions(self):
        a = [[dict(x=.25, y=.5, t=5)]]
        b = [[dict(x=.25, y=.5, t=20)]]
        self.assertEqual(compare_points(a, b), 0)
        b[0][0]["x"] += 1/SIDE
        self.assertAlmostEqual(compare_points(a, b), 1)

    def test_reassigned_point_is_detected_even_if_total_matches(self):
        p = dict(x=.2, y=.3)
        self.assertIsNone(compare_points([[p], [p, p]], [[p, p], [p]]))
        self.assertIsNone(compare_points([[p]], []))

    def test_route_speed_limit(self):
        from site_catalog import MAX_ROUTE_SPEED, validate
        row = dict(char="山", paths=[[[10, 20], [30, 40]]], lines=1, seconds=1,
                   speed=MAX_ROUTE_SPEED, score=99)
        validate(row)
        with self.assertRaises(ValueError):
            validate(dict(row, speed=MAX_ROUTE_SPEED+1))
