import unittest
from unittest.mock import Mock, patch

import numpy as np

from inverse_strokes import (accept, capped, diagonal, guided, has_crossing,
                             has_diagonal, horizontal_seed, junction, RELATED)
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
        row = dict(load(WINDOWS_CATALOG)["本"], score=98.89)
        paths = [[[20, 50], [80, 50]]]
        handle = Mock()
        handle.evaluate.return_value = paths
        with patch("inverse_strokes.measure", return_value={"score": 90, "speed": 285, "lines": 1, "seconds": 1.0}) as check:
            self.assertIs(guided(handle, row), row)
        check.assert_called_once_with(handle, "本", paths, limit=7.3)
        self.assertTrue(handle.evaluate.call_args.args[1]["guided"])

    def test_saved_folds(self):
        rows = load(WINDOWS_CATALOG)
        for char in "一二三":
            self.assertEqual(rows[char]["score"], 99.95)
            self.assertEqual(rows[char]["source"], "inverse")
        self.assertEqual(rows["十"]["score"], 99.95)
        self.assertEqual(rows["十"]["source"], "cap")
        self.assertIs(capped(None, rows["十"]), rows["十"])

    def test_connected_arms(self):
        pixels = np.zeros((128, 128), dtype=int)
        ref = {"pixels": pixels.ravel()}
        pixels[64, 30:96] = 255
        pixels[40:64, 64] = 255
        self.assertFalse(has_crossing(ref))  # T
        pixels[67, 30:96] = 255
        self.assertFalse(has_crossing(ref))  # nearby disconnected line
        pixels[67] = 0
        pixels[65:95, 64] = 255
        self.assertTrue(has_crossing(ref))
        pixels[:] = 0
        for i in range(30, 96):
            pixels[i, i] = pixels[i, 128-i] = 255
        self.assertTrue(has_crossing(ref))  # diagonal X

    def test_cap_search_checks_full_score(self):
        row = dict(load(WINDOWS_CATALOG)["本"], score=98.89)
        paths = [[[20, 49], [20, 51], [80, 50]]]
        handle = Mock()
        handle.evaluate.return_value = paths
        result = dict(score=99.95, speed=285, lines=1, seconds=1.0)
        with patch("inverse_strokes.measure", return_value=result) as check:
            best = capped(handle, row)
        check.assert_called_once_with(handle, "本", paths, limit=7.3)
        self.assertTrue(handle.evaluate.call_args.args[1]["caps"])
        self.assertEqual(best["paths"], paths)
        self.assertEqual(best["source"], "cap")

    def test_detect_sustained_diagonal(self):
        self.assertTrue(has_diagonal([[[20, 10], [24, 14], [28, 18]]]))
        self.assertTrue(has_diagonal([[[80, 20], [70, 30]]]))
        self.assertFalse(has_diagonal([[[20, 10], [24, 14], [20, 10]]]))
        self.assertFalse(has_diagonal([[[20, 10], [40, 11], [41, 70]]]))

    def test_diagonal_needs_fewer_errors(self):
        row = dict(char="本", score=98.8, paths=[[[10, 10], [30, 30]]])
        trial = dict(row, score=99.1)
        handle = Mock()
        ref = {"pixels": np.zeros(128**2)}
        with patch("inverse_strokes.accept", return_value=trial), patch(
                "inverse_strokes.mismatch", side_effect=[7, 7, 7, 6]):
            self.assertIs(diagonal(handle, row, ref), row)
            self.assertIs(diagonal(handle, row, ref), trial)
        self.assertTrue(handle.evaluate.call_args.args[1]["diagonal"])

    def test_saved_hon(self):
        rows = load(WINDOWS_CATALOG)
        self.assertTrue(set(RELATED) <= rows.keys())
        self.assertEqual(len(RELATED), len(set(RELATED)))
        self.assertGreaterEqual(rows["本"]["score"], 99.69)
        perfect = dict(rows["本"], score=99.95)
        self.assertIs(junction(None, perfect, None), perfect)

    def test_junction_compares_full_score_and_centerline(self):
        row = dict(char="未", score=98.49, paths=[])
        ref = {"pixels": np.zeros(128**2)}
        trials = [dict(row, score=score) for score in (99.1, 99.4, 99.2)]
        with patch("inverse_strokes.joint_candidates", return_value=[1, 2, 3]), patch(
                "inverse_strokes.accept", side_effect=trials), patch(
                "inverse_strokes.mismatch", side_effect=[100, 30, 101, 25]):
            self.assertIs(junction(None, row, ref), trials[-1])

    def test_saved_ki(self):
        row = load(WINDOWS_CATALOG)["木"]
        self.assertEqual(row["score"], 99.95)
        self.assertIs(diagonal(None, row, None), row)

    def test_reject_overtime(self):
        row = dict(load(WINDOWS_CATALOG)["本"], score=98.89)
        with patch("inverse_strokes.measure") as check:
            self.assertIs(accept(None, row, [[[10, 10], [90, 90]]]*10, "guided"), row)
        check.assert_not_called()
