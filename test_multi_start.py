import unittest
from unittest.mock import Mock

from multi_start import score, select, trace
from site_routes import estimate


class MultiStartTests(unittest.TestCase):
    def test_return_pass(self):
        for char, count in (("半", 5), ("丁", 2)):
            direct = trace(char, [170, 179], 0)
            folded = trace(char, [170, 179], .65)
            self.assertEqual(len(folded), count)
            self.assertGreater(estimate(folded)[1], estimate(direct)[1])
            self.assertEqual(estimate(folded)[0], 285)

    def test_time_budget(self):
        line = [[10, 50], [90, 50]]
        paths = [line] * 8
        self.assertGreater(estimate(paths)[0], 285)
        speed, seconds = estimate(paths, limit=9)
        self.assertEqual(speed, 285)
        self.assertTrue(7.3 < seconds <= 9)
        self.assertIsNone(score(Mock(), "演", [line]*9, 9))
        with self.assertRaises(ValueError):
            estimate(paths, limit=9.1)

    def test_select(self):
        base = dict(char="演", score=99.49, seconds=7.29)
        rows = {"演": base}
        tie = dict(base, seconds=7)
        self.assertIs(select(rows, [None, tie, dict(base, score=98)])["演"], base)
        hit = dict(base, score=99.50)
        short = dict(hit, seconds=7)
        self.assertIs(select(rows, [short, hit])["演"], short)
        self.assertIs(rows["演"], base)
