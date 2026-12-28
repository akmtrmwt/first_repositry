import json
import os
import shutil
import unittest
from pathlib import Path

from playwright.sync_api import Error, sync_playwright

from draw import DENSE, LOCAL, trajectory
from local_score import base_width, renderer
from optimize_ki import samples


class DenseTest(unittest.TestCase):
    def test_routes(self):
        paths = json.loads((LOCAL.parent/"profiles/dense.json").read_text())
        self.assertEqual(set(paths), set(DENSE))
        for char, count, width in [("議", 20, .025), ("鬱", 29, .021)]:
            self.assertEqual(len(DENSE[char]), count)
            self.assertEqual(base_width(char), width)
            route = trajectory(char, 1, 0, 0, profile="optimized")
            self.assertEqual(len(route), count)
            self.assertTrue(all(len(line) >= 2 for line in route))
            elapsed = samples(paths[char], speed=300, char=char)["strokes"][-1][-1]["t"]
            self.assertLess(elapsed, 8200)
        self.assertEqual(base_width("時"), .033)

    @unittest.skipUnless(os.getenv("BIMOJI_FONT"), "set BIMOJI_FONT to the site subset")
    def test_no_silent_fallback(self):
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
            handle = renderer(browser, Path(os.environ["BIMOJI_FONT"]))
            with self.assertRaisesRegex(Error, "鬱 requires"):
                handle.evaluate("render => render({char:'鬱',strokes:[]})")
            browser.close()
