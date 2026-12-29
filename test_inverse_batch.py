import unittest

import numpy as np

from inverse_batch import compact, cohort, seeds
from optimize_ki import samples
from inverse_checkpoint import boundaries


class BatchTests(unittest.TestCase):
    def test_frozen_cohort_boundary(self):
        rows = {c: dict(char=c,score=s) for c,s in zip("一二三", (99.29,99.30,99.00))}
        self.assertEqual([r["char"] for r in cohort(rows)], ["三","一"])

    def test_band_and_partial_block(self):
        rows = {c: dict(char=c,score=s) for c,s in zip("一二三四氏", (99.29,99.30,99.69,99.70,99.5))}
        self.assertEqual([r["char"] for r in cohort(rows, 99.30, 99.70)], ["二","氏","三"])
        self.assertEqual(boundaries(990), list(range(100, 901, 100)) + [990])
        self.assertEqual(boundaries(100), [100])
        self.assertEqual(boundaries(0), [])

    def test_compact_keeps_bounds_and_bends(self):
        lines = [[[1,1],[2,1],[3,1],[3,2]], [[5,5],[5,5]]]
        self.assertEqual(compact(lines,.01), [[[1,1],[3,1],[3,2]]])

    def test_long_trace_has_capacity_for_local_edits(self):
        pixels = np.zeros((128,128))
        pixels[15:110:10,20:100] = 255
        options = list(seeds(dict(pixels=pixels,bounds=[160,180])))
        self.assertEqual(len(options), 18)
        for _, tolerance, paths in options:
            self.assertGreater(tolerance, 0)
            self.assertEqual(len(paths), 10)
            self.assertLessEqual(sum(map(len,samples(paths,speed=570)["strokes"])),480)
