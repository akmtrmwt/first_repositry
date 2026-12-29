import unittest
import numpy as np

from compare995 import shape_stats


class ShapeTest(unittest.TestCase):
    def test_only_well_oriented_diagonals(self):
        points = np.array([[0,0,1,0], [0,0,-1,0], [0,0,0,-1],
                           [0,0,0,.65], [0,0,0,.1]])
        self.assertEqual(shape_stats(points), (5,4,2))
