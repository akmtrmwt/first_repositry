import os
import shutil
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from playwright.sync_api import sync_playwright

from joint_routes import optimize
from local_score import renderer
from site_catalog import WINDOWS_CATALOG, load
from site_routes import measure
from windows_routes import bind, read_refs


class JointTests(unittest.TestCase):
    def test_skip_goal_and_custom_model(self):
        rows = load(WINDOWS_CATALOG)
        for c in "一氏":
            self.assertIs(optimize(None, rows[c], 240, 100), rows[c])

    def test_proxy_only_proposes(self):
        handle = Mock()
        row = {"char": "川", "paths": [[[20, 30], [40, 50]]], "score": 99.4}
        handle.evaluate.return_value = [[[20, 31], [40, 50]]]
        with patch("inverse_strokes.measure", return_value={"score": 99.39}), \
             patch("inverse_strokes.validate"):
            self.assertIs(optimize(handle, row, 240, 200), row)
        params = handle.evaluate.call_args.args[1]
        self.assertTrue(params["joint"] and params["budget"])
        self.assertEqual(params["goal"], .995)

    @unittest.skipUnless(os.getenv("BIMOJI_REFS") and os.getenv("BIMOJI_FONT"),
                         "requires Windows references and site font")
    def test_real_search(self):
        refs, _ = read_refs(Path(os.environ["BIMOJI_REFS"]))
        row = load(WINDOWS_CATALOG)["案"]
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
            handle = bind(renderer(browser, Path(os.environ["BIMOJI_FONT"])), "案", refs["案"])
            result = optimize(handle, row, 240, 110, goal=99.95)
            metrics = measure(handle, "案", result["paths"])
            browser.close()
        self.assertEqual(metrics["score"], result["score"])
        self.assertGreaterEqual(result["score"], row["score"])
        self.assertLessEqual(result["seconds"], 7.3)
