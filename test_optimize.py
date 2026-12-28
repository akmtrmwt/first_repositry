import os
import shutil
import unittest
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import sync_playwright

from draw import PROFILES
from local_score import renderer
from optimize_ki import align, samples, validate


class OptimizeTest(unittest.TestCase):
    def test_resampling_and_speed(self):
        paths = [[(10, 10), (40, 50)]]
        line = samples(paths, speed=50, spacing=10, side=100)["strokes"][0]
        self.assertEqual(len(line), 6)
        self.assertEqual(line[-1], dict(x=.4, y=.5, t=1000))
        with self.assertRaises(ValueError):
            samples(paths, speed=0)

    def test_align_horizontal(self):
        import numpy as np
        path = align([[(0, 10), (100, 10)]], np.array([179.2, 10]))
        self.assertEqual(path, [[[16.9, 50], [83.1, 50]]])

    def test_speed_does_not_shift_path(self):
        def xy(speed):
            return [[(p["x"], p["y"]) for p in stroke]
                    for stroke in samples(PROFILES["fitted"], speed)["strokes"]]
        self.assertEqual(xy(180), xy(280))

    def test_robust_selection(self):
        with patch("optimize_ki.replay", side_effect=[
            dict(score=s) for s in [99, 99, 95, 98, 98, 96]
        ]):
            high_peak = validate(None, PROFILES["fitted"])
            stable = validate(None, PROFILES["fitted"])
            self.assertGreater(stable, high_peak)

    def test_path_budget(self):
        for a, b in zip(PROFILES["optimized"], PROFILES["fitted"], strict=True):
            self.assertEqual(len(a), len(b))
        elapsed = samples(PROFILES["optimized"], 180)["strokes"][-1][-1]["t"]
        self.assertLess(elapsed, 8200)

    @unittest.skipUnless(os.getenv("BIMOJI_FONT"), "set BIMOJI_FONT to the model WOFF2")
    def test_score_gain(self):
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
            handle = renderer(browser, Path(os.environ["BIMOJI_FONT"]))
            before = validate(handle, PROFILES["fitted"])
            after = validate(handle, PROFILES["optimized"])
            browser.close()
            self.assertGreater(after[0], before[0])
