import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import layout_fit as fit
from site_catalog import WINDOWS_CATALOG, load, route_id


class PrepareTest(unittest.TestCase):
    def test_preserve_snapshot_and_existing_candidate(self):
        rows = {"半": dict(char="半", score=99.73, paths=[], speed=570),
                "一": dict(char="一", score=99.80, paths=[], speed=570)}
        with tempfile.TemporaryDirectory() as folder, patch.object(fit, "load", return_value=rows):
            root = Path(folder)
            with patch.object(fit, "WINDOWS_CATALOG", root/"live"):
                fit.WINDOWS_CATALOG.write_text("original")
                fit.prepare(root, 99.8)
                self.assertFalse((root/"一.json").exists())
                dest = root/"半.json"
                saved = json.loads(dest.read_text(encoding="utf8"))
                self.assertEqual(saved["input"], route_id(rows["半"]))
                saved["row"]["score"] = 99.81
                dest.write_text(json.dumps(saved))
                fit.WINDOWS_CATALOG.write_text("updated")
                fit.prepare(root, 99.8)
                self.assertEqual((root/"base.jsonl").read_text(), "original")
                self.assertEqual(json.loads(dest.read_text()), saved)


@unittest.skipUnless(os.getenv("BIMOJI_LAYOUT") and os.getenv("BIMOJI_CUSTOM"),
                     "requires the compiled layout library and local Windows references")
class LayoutTest(unittest.TestCase):
    def test_verified_and_resumable(self):
        fit.init(Path(os.environ["BIMOJI_LAYOUT"]), Path(os.environ["BIMOJI_CUSTOM"]))
        self.addCleanup(fit.j.pw.stop)
        self.addCleanup(fit.j.browser.close)
        rows = load(WINDOWS_CATALOG)
        with tempfile.TemporaryDirectory() as folder:
            for char in "氏候報貧":
                row = rows[char]
                path = Path(folder)/f"{char}.json"
                path.write_text(json.dumps(dict(input=route_id(row), before=row["score"],
                                                row=row, stages=[])), encoding="utf8")
                task = path, 716000, 500, 99.95, 0, char == "候", char == "報", char == "貧"
                _, before, after = fit.improve(task)
                self.assertGreaterEqual(after, before)
                saved = path.read_bytes()
                self.assertEqual(fit.improve(task), (char, after, after))
                self.assertEqual(path.read_bytes(), saved)
                handle = fit.j.bind(fit.j.render, char, fit.j.models[char])
                try:
                    replay = fit.check(handle, char, json.loads(saved)["row"]["paths"])
                    self.assertEqual(replay["score"], after)
                finally:
                    handle.dispose()
