import unittest

import numpy as np

from inverse_ri import project


class InverseTests(unittest.TestCase):
    def setUp(self):
        self.mask = np.zeros((128,128), bool)
        self.mask[60,25:96] = True
        self.mask[20:101,60] = True

    def test_pixel_centers_round_trip(self):
        center = np.array([126,124.5])
        lines = project(self.mask, [162,171], center)
        pixels = (np.vstack(lines)*2.56-center)*104/171+63.5
        np.testing.assert_allclose(pixels, np.rint(pixels), atol=1e-9)
        self.assertEqual(set(map(tuple, np.rint(pixels))), set(zip(*np.nonzero(self.mask.T))))

    def test_cap_bounds(self):
        box = np.array([162,171])
        center = np.array([126,124.5])
        points = np.vstack(project(self.mask,box,center,True))*2.56
        np.testing.assert_allclose(points.min(0),center-box/2+4.15)
        np.testing.assert_allclose(points.max(0),center+box/2-4.15)
