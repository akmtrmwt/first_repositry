import unittest
from unittest.mock import Mock, patch

import numpy as np

from inverse_strokes import accept, guided, horizontal_seed
from site_catalog import WINDOWS_CATALOG, load


class InverseStrokeTests(unittest.TestCase):
    def test_fold_each_band_separately(self):
        pixels = np.zeros((128, 128), dtype=int)
        pixels[30, 25:96] = 255
        pixels[90, 16:112] = 255
        ref = {"pixels": pixels.flatten()}
        top, bottom = horizontal_seed(ref, 2)
        for line in (top, bottom):
            half = len(line)//2
            self.assertEqual([x for x, y in line[:half]], [x for x, y in reversed(line[half:])])
            self.assertLess(line[0][1], line[-1][1])
        self.assertLess(max(y for x, y in top), min(y for x, y in bottom))
        with self.assertRaises(ValueError):
            horizontal_seed(ref, 3)

    def test_full_score_wins_over_skeleton_fit(self):
        row = load(WINDOWS_CATALOG)["木"]
        paths = [[[20, 50], [80, 50]]]
        handle = Mock()
        handle.evaluate.return_value = paths
        with patch("inverse_strokes.measure", return_value={"score": 90, "speed": 285, "lines": 1, "seconds": 1.0}) as check:
            self.assertIs(guided(handle, row), row)
        check.assert_called_once_with(handle, "木", paths)
        self.assertTrue(handle.evaluate.call_args.args[1]["guided"])

    def test_saved_folds(self):
        rows = load(WINDOWS_CATALOG)
        for char in "一二三":
            self.assertEqual(rows[char]["score"], 99.95)
            self.assertEqual(rows[char]["source"], "inverse")
        self.assertGreaterEqual(rows["十"]["score"], 99.5)

    def test_reject_overtime(self):
        row = load(WINDOWS_CATALOG)["木"]
        with patch("inverse_strokes.measure") as check:
            self.assertIs(accept(None, row, [[[10, 10], [90, 90]]]*10, "guided"), row)
        check.assert_not_called()
