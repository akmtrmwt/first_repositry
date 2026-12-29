import os
import shutil
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from playwright.sync_api import sync_playwright

from joint_routes import optimize, select_band
from local_score import renderer
from site_catalog import WINDOWS_CATALOG, load
from site_routes import measure
from windows_routes import bind, read_refs


class JointTests(unittest.TestCase):
    def test_band_uses_initial_scores_and_excludes_custom_model(self):
        rows = {c: dict(char=c, score=v) for c,v in
                zip("上下左右氏", (98.99, 99, 99.29, 99.30, 99.02))}
        selected = select_band(rows, 99, 99.30, 10)
        self.assertEqual(selected, ["左", "下"])
        self.assertEqual(select_band(rows, 99, 99.30, 1), ["左"])
        self.assertEqual(select_band(rows, 99, 99.30, 1, "上下下"), ["下"])
        with self.assertRaises(ValueError):
            select_band(rows, 99, 99.30, 1, "下外")
        with self.assertRaises(ValueError):
            select_band(rows, 99, 99.30, 1, "")
        rows["左"]["score"] = 99.43
        self.assertEqual(selected, ["左", "下"])

    def test_skip_goal_and_custom_model(self):
        rows = load(WINDOWS_CATALOG)
        for c in "一氏":
            self.assertIs(optimize(None, rows[c], 240, 100), rows[c])

    def test_redraw_enables_refinement(self):
        row = load(WINDOWS_CATALOG)["案"]
        handle = Mock()
        handle.evaluate.return_value = row["paths"]
        self.assertIs(optimize(handle, row, 340, 300, goal=99.95, redraw=True), row)
        params = handle.evaluate.call_args.args[1]
        self.assertTrue(params["redraw"] and params["refine"])

    def test_rebuild_enables_joint_redraw(self):
        row = load(WINDOWS_CATALOG)["丁"]
        handle = Mock()
        handle.evaluate.return_value = row["paths"]
        self.assertIs(optimize(handle, row, 402, 360, goal=99.95, rebuild=True), row)
        params = handle.evaluate.call_args.args[1]
        self.assertTrue(all(params[k] for k in ("joint", "refine", "redraw", "rebuild", "budget")))

    def test_collapsed_candidate_preserves_current_path(self):
        row = load(WINDOWS_CATALOG)["案"]
        handle = Mock()
        handle.evaluate.return_value = [[[40, 30], [40.1, 30.1]]]
        with patch("joint_routes.accept") as accept:
            self.assertIs(optimize(handle, row, 240, 200, refine=True), row)
            accept.assert_not_called()

    def test_proxy_only_proposes(self):
        handle = Mock()
        row = dict(load(WINDOWS_CATALOG)["川"], score=99.4)
        handle.evaluate.return_value = [[[20, 31], [40, 50]]]
        with patch("inverse_strokes.measure", return_value={"score": 99.39}), \
             patch("inverse_strokes.validate"):
            self.assertIs(optimize(handle, row, 240, 200, refine=True), row)
        params = handle.evaluate.call_args.args[1]
        self.assertTrue(params["joint"] and params["budget"] and params["refine"])
        self.assertEqual(params["goal"], .995)

    @unittest.skipUnless(os.getenv("BIMOJI_REFS") and os.getenv("BIMOJI_FONT"),
                         "requires Windows references and site font")
    def test_real_search(self):
        refs, _ = read_refs(Path(os.environ["BIMOJI_REFS"]))
        row = load(WINDOWS_CATALOG)["案"]
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
            handle = bind(renderer(browser, Path(os.environ["BIMOJI_FONT"])), "案", refs["案"])
            result = optimize(handle, row, 340, 110, goal=99.95, redraw=True)
            metrics = measure(handle, "案", result["paths"])
            rebuilt = optimize(handle, row, 402, 110, goal=99.95, rebuild=True)
            checked = measure(handle, "案", rebuilt["paths"])
            browser.close()
        self.assertEqual(checked["score"], rebuilt["score"])
        self.assertGreaterEqual(rebuilt["score"], row["score"])
        self.assertLessEqual(rebuilt["seconds"], 7.3)
        self.assertEqual(metrics["score"], result["score"])
        self.assertGreaterEqual(result["score"], row["score"])
        self.assertLessEqual(result["seconds"], 7.3)
