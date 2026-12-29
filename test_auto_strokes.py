import unittest

import numpy as np

from auto_strokes import extract
from multi_start import fit_guides, sample_guides
from site_routes import estimate


class StrokeExtractionTests(unittest.TestCase):
    def setUp(self):
        self.mask = np.zeros((128, 128), dtype=np.uint8)

    def guides(self):
        return extract({"pixels": self.mask.ravel()})

    def test_cross_joins_axes_and_folds_only_horizontal(self):
        self.mask[64, 20:101] = 255
        self.mask[20:101, 64] = 255
        guides = self.guides()
        self.assertEqual(len(guides), 2)
        flat, upright = sorted(guides, key=lambda g: not g[1])
        self.assertTrue(flat[1])
        self.assertFalse(upright[1])
        self.assertEqual(flat[0], [[17.5, 64], [102.5, 64]])
        direct = sample_guides(guides, [182, 182], 0)
        folded = sample_guides(guides, [182, 182], .65)
        for (line, horizontal), a, b in zip(guides, direct, folded):
            self.assertEqual(len(b), len(a)*(2 if horizontal else 1))

    def test_t_junction_has_no_overshoot(self):
        self.mask[40, 20:100] = 255
        self.mask[40:100, 60] = 255
        stem, = [g for g, flat in self.guides() if not flat]
        self.assertEqual(stem[0], [60, 40])
        self.assertGreater(stem[-1][1], 99)

    def test_closed_outline_keeps_loop(self):
        self.mask[20:91, [20, 90]] = 255
        self.mask[[20, 90], 20:91] = 255
        (loop, flat), = self.guides()
        self.assertEqual(loop[0], loop[-1])
        self.assertFalse(flat)

    def test_reduce_return_passes_to_fit(self):
        guides = [([(16, y), (112, y)], True) for y in range(20, 110, 10)]
        box = [182, 182]
        self.assertGreater(estimate(sample_guides(guides, box, .65), limit=9)[0], 285)
        paths = fit_guides(guides, box, .65, 9)
        self.assertEqual(len(paths), len(guides))
        self.assertEqual(estimate(paths, limit=9)[0], 285)
        self.assertLessEqual(estimate(paths, limit=9)[1], 9)

    def test_empty_and_diagonal(self):
        self.assertEqual(self.guides(), [])
        np.fill_diagonal(self.mask[20:100, 20:100], 255)
        (line, flat), = self.guides()
        self.assertFalse(flat)
        self.assertEqual(len(line), 2)
