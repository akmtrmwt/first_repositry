import base64
import unittest
from unittest.mock import Mock, patch

import numpy as np

from component_fit import components, refine


class ComponentTest(unittest.TestCase):
    def setUp(self):
        ink = np.zeros((128, 128), dtype=np.uint8)
        ink[20, 20:26] = 255
        ink[75, 16:95] = 255
        self.ref = dict(pixels=ink.ravel().tolist())
        ink[20, 25] = 0
        ink[21, 25] = 255
        self.rendered = dict(pixels=base64.b64encode(ink), origin=[24, 24], bounds=[208, 208])

        def point(x, y):
            return [(2*x+1)/2.56, (2*y+1)/2.56]

        self.row = dict(char="寸", score=99.79, paths=[
            [point(20, 20), point(23, 20)], [point(23, 20), point(25, 21)],
            [point(16, 75), point(94, 75)]])

    def test_match_only_short_isolated_ink(self):
        groups = components(self.row, self.rendered, self.ref)
        self.assertEqual(len(groups), 1)
        self.assertEqual(groups[0]["indices"], [0, 1])
        self.assertEqual(groups[0]["pixels"], list(range(20*128+20, 20*128+26)))
        self.assertEqual(components(self.row, self.rendered, self.ref, max_pixels=5), [])

    def test_shared_stroke_excluded(self):
        paths = self.row["paths"]
        paths.append([paths[0][0], paths[2][0]])
        self.assertEqual(components(self.row, self.rendered, self.ref), [])

    def test_no_change_on_identical_centerline(self):
        identical = dict(pixels=list(base64.b64decode(self.rendered["pixels"])))
        self.assertEqual(components(self.row, self.rendered, identical), [])

    def test_only_verified_gain_survives(self):
        handle = Mock()
        handle.evaluate.return_value = self.row["paths"]
        better = dict(self.row, score=99.86)
        with patch("component_fit.render_path", return_value=self.rendered), \
                patch("component_fit.check", side_effect=[None, self.row, better]):
            for expected in (self.row, self.row, better):
                self.assertIs(refine(handle, self.row, self.ref), expected)
