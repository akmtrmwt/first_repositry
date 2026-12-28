import unittest

import numpy as np

from draw import TA_PROFILES, draw, trajectory
from fit_ta import measure
from optimize_ki import samples


class TaTest(unittest.TestCase):
    def test_grid(self):
        mask = np.zeros((128, 128))
        for i in [20, 64, 108]:
            mask[i-4:i+4] = 255
            mask[:, i-4:i+4] = 255
        paths, widths = measure(mask)
        self.assertEqual([len(line) for line in paths], [2, 3, 2, 2, 2])
        self.assertEqual(paths[2][0][0], 50)
        self.assertTrue(np.allclose(widths, 8*70/104))
        with self.assertRaises(ValueError):
            measure(np.zeros_like(mask))

    def test_route(self):
        paths = trajectory("田", 1, 0, 0, profile="ta")
        self.assertEqual(list(map(len, paths)), [4, 5, 4, 2, 2])
        with self.assertRaises(ValueError):
            trajectory("木", 1, 0, 0, profile="ta")
        for speeds in ([225], [225]*4+[float("nan")]):
            with self.assertRaises(ValueError):
                draw(None, None, paths, 7, speeds)
        for stage in TA_PROFILES.values():
            self.assertEqual(len(stage["speeds"]), 5)
            elapsed = sum(samples([line], speed)["strokes"][0][-1]["t"]
                          for line, speed in zip(stage["paths"], stage["speeds"], strict=True))
            self.assertLess(elapsed, 8200)
