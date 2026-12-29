import json
import os
import shutil
import unittest
from pathlib import Path

import numpy as np
from playwright.sync_api import sync_playwright

from local_score import mouse_widths, placement, renderer, replay, rounded
from skeleton import component_count, fragmentation_loss, geometry, thin

FILES = sorted((Path(__file__).parent / "fixtures/ki").glob("*.json"))


class ScoreTest(unittest.TestCase):
    def test_placement(self):
        self.assertEqual(placement(9750, (0, 0), 1), 9750)
        self.assertEqual(placement(9750, (.01, .01), .95), 9750)
        self.assertEqual(placement(9750, (0, 0), 1.31), 4875)
        self.assertLess(placement(9750, (.05, 0), 1), 9750)

    def test_duel5(self):
        from diagnose_asai import baseline
        from local_score import score
        self.assertEqual(placement(9750, (.05, 0), 1, side=179), 9497)
        self.assertEqual(placement(9750, (0, 0), 1.15, side=200), 9476)
        images = dict(baseline()["images"], duel_rules=5)
        fixed = score(images)
        self.assertEqual(fixed["score"], 96.61)
        self.assertEqual(score(dict(images, ink=None)), fixed)

    def test_duel6(self):
        from skeleton import area_loss
        self.assertEqual(placement(9750, (.05, 0), 1, side=179, rules=6), 9624)
        self.assertEqual(placement(9750, (0, 0), 1.15, side=200, rules=6), 9542)
        for args in [(.9, .75, 490), (1, .92, 490), (1, .75, 320)]:
            self.assertEqual(area_loss(*args), 0)
        self.assertAlmostEqual(area_loss(1, .87, 405), .0125)
        self.assertAlmostEqual(area_loss(1, .7, 500), .065)

    def test_hi_central_gap(self):
        from local_score import central_gap_factor
        mask = np.zeros((128, 128))
        mask[20:95, [50, 76]] = 1
        self.assertEqual(central_gap_factor(mask), 1)
        mask[35:45, 55:72] = 1
        self.assertAlmostEqual(central_gap_factor(mask), .55)

    def test_fragmentation(self):
        ref = np.zeros((128, 128))
        ref[40:44, 10:80] = 1
        path = ref.copy()
        path[:, 30:32] = 0
        path[60, 10:41] = 1  # 31 pixels are ignored
        self.assertEqual(component_count(path, 2), 2)
        self.assertEqual(component_count(path, 3), 1)
        self.assertEqual(fragmentation_loss(ref, path, .95), .035)
        path[:, 32] = 0
        self.assertEqual(fragmentation_loss(ref, path, .95), .07)
        self.assertEqual(fragmentation_loss(path, ref, .95), 0)
        self.assertEqual(fragmentation_loss(ref, path, .55), 0)
        self.assertAlmostEqual(fragmentation_loss(ref, path, .60), .03)
        path[60, 41] = 1
        path[80, 10:42] = 1
        self.assertEqual(fragmentation_loss(ref, path, .95), .14)

    def test_geometry(self):
        mask = np.zeros((128, 128))
        mask[42:48, 15:113] = mask[15:113, 61:67] = 1
        box = np.array([98, 98])
        self.assertLess(thin(mask).sum(), mask.sum())
        self.assertAlmostEqual(geometry(mask, mask, box, box, 1), 1)
        shifted = np.roll(mask, 10, axis=0)
        report = {}
        score = geometry(mask, shifted, box, box, .5, report=report)
        self.assertLess(score, 1)
        self.assertEqual(score, geometry(mask, shifted, box, box, .5))
        terms = ("mass", "direction", "length", "aspect", "crossing", "bar", "distant")
        self.assertAlmostEqual(sum(report[t + "_loss"] for t in terms), 100 - report["layout"])

    def test_widths_from_mouse_samples(self):
        self.assertEqual(len(FILES), 9)
        for path in FILES:
            with self.subTest(path=path.name):
                data = json.loads(path.read_text(encoding="utf8"))
                for stroke in data["received"]["strokes"]:
                    raw = [{k: p[k] for k in ("x", "y", "t")} for p in stroke]
                    for point, saved in zip(mouse_widths(raw), stroke, strict=True):
                        self.assertAlmostEqual(point["width"], saved["width"], places=12)

    @unittest.skipUnless(os.getenv("BIMOJI_FONT"), "set BIMOJI_FONT to the model WOFF2")
    def test_browser_replay(self):
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
            handle = renderer(browser, Path(os.environ["BIMOJI_FONT"]))
            for path in FILES:
                data = json.loads(path.read_text(encoding="utf8"))
                expected = data["expected"]
                for rebuild in (False, True):
                    with self.subTest(path=path.name, rebuild=rebuild):
                        actual = replay(handle, data["received"], rebuild)
                        delta = rounded(100*expected["score"])-rounded(100*actual["score"])
                        self.assertLessEqual(abs(delta), 1)
                        for key in ("size", "offset", "recall", "precision", "ink"):
                            self.assertEqual(actual[key], expected[key])
            browser.close()
