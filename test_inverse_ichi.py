import os
import shutil
import unittest
from pathlib import Path

from playwright.sync_api import sync_playwright

from inverse_ichi import fit, inverse_seed
from local_score import renderer
from site_catalog import WINDOWS_CATALOG, load, route_id
from windows_routes import bind, read_refs


class IchiTests(unittest.TestCase):
    def test_fold(self):
        pixels = [0]*128**2
        for x in range(18, 112):
            pixels[64*128+x] = 255
        line, = inverse_seed({"pixels": pixels})
        self.assertEqual(len(line), 40)
        for top, bottom in zip(line[:20], reversed(line[20:])):
            self.assertEqual(top[0], bottom[0])
            self.assertAlmostEqual(bottom[1]-top[1], 1.9)
        pixels[64*128+40] = 0
        with self.assertRaises(ValueError):
            inverse_seed({"pixels": pixels})

    @unittest.skipUnless(os.getenv("BIMOJI_REFS") and os.getenv("BIMOJI_FONT"),
                         "requires the Windows references and distribution font")
    def test_rebuild(self):
        ref = read_refs(Path(os.environ["BIMOJI_REFS"]))[0]["一"]
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
            handle = renderer(browser, Path(os.environ["BIMOJI_FONT"]))
            row, _, report = fit(bind(handle, "一", ref), ref)
            browser.close()
        self.assertEqual(route_id(row), route_id(load(WINDOWS_CATALOG)["一"]))
        self.assertEqual(row["score"], 99.95)
        self.assertEqual(report["layout"], 100)
        self.assertEqual(report["agreement"], 100)
