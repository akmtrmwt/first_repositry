import unittest
from unittest.mock import patch

from auto_pass import check, cohort
from site_catalog import CATALOG, DUEL_SPEED, WINDOWS_CATALOG, load, load_duel, route_id
from site_routes import estimate


class AutoPassTests(unittest.TestCase):
    def test_duel_speed_and_audit_id(self):
        original = load(CATALOG)["千"]
        faster = load_duel(CATALOG)["千"]
        self.assertEqual(faster["speed"], 570)
        self.assertEqual(faster["paths"], original["paths"])
        self.assertNotEqual(route_id(faster), route_id(original))
        self.assertEqual(faster["seconds"], round(estimate(original["paths"], speed=570)[1], 3))

    def test_early_exit(self):
        rows = load(WINDOWS_CATALOG)
        chars = cohort(rows)
        self.assertTrue(set(chars) <= set(rows))
        self.assertTrue(all(rows[c]["score"] < 99.5 for c in chars))
        self.assertNotIn("氏", chars)
        self.assertNotIn("半", chars)

    def test_guard(self):
        line = [[10, 50], [90, 50]]
        with patch("auto_pass.measure") as measure:
            self.assertIsNone(check(None, "千", [line]*20))
            measure.assert_not_called()
            measure.return_value = dict(points=501, score=99.6, seconds=8, speed=570, lines=1)
            self.assertIsNone(check(None, "千", [line]))
            measure.assert_called_once_with(None, "千", [line], speed=DUEL_SPEED)
        for speed in [0, -1, 1001]:
            with self.assertRaises(ValueError):
                estimate([line], speed=speed)
