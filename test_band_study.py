import unittest

from band_study import library, match, select, shape
from site_catalog import WINDOWS_CATALOG, load
from staged_fit import graft


class BandTests(unittest.TestCase):
    def test_bounds(self):
        rows = {n: {"score": n} for n in (99.19, 99.20, 99.29, 99.30)}
        self.assertEqual([r["score"] for r in select(rows)], [99.20, 99.29])

    def test_shape_ignores_short_marks(self):
        self.assertIsNone(shape([[12, 15], [14, 17]]))
        self.assertIsNone(shape([[12, 15], [12, 15]]))

    def test_donor_selection_and_transfer(self):
        source = {"木": dict(score=99.95, paths=[[[1, 1],[1, 11]], [[1, 1],[11, 1]]]),
                  "未": dict(score=99.91, paths=[[[1, 1],[1, 20]]])}
        row = dict(char="休", paths=[[[1, 1], [2, 2]], [[10, 30], [10, 50]]])
        choices = library(source)
        self.assertEqual(len(choices), 2)
        self.assertEqual(match(row, choices), ("木", [0], [1]))
        for paths in graft(row, source, match(row, choices)):
            self.assertEqual(paths[0], row["paths"][0])

    def test_all_targets_have_a_match(self):
        rows = load(WINDOWS_CATALOG)
        donors = library(rows)
        for row in select(rows):
            donor, src, dst = match(row, donors)
            self.assertEqual(rows[donor]["score"], 99.95)
            self.assertTrue(src and dst)
