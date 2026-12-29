import json
import os
from pathlib import Path
import tempfile
import unittest

import layout_fit as fit
from site_catalog import WINDOWS_CATALOG, load, route_id


@unittest.skipUnless(os.getenv("BIMOJI_LAYOUT") and os.getenv("BIMOJI_CUSTOM"),
                     "requires the compiled layout library and local Windows references")
class LayoutTest(unittest.TestCase):
    def test_verified_and_resumable(self):
        fit.init(Path(os.environ["BIMOJI_LAYOUT"]), Path(os.environ["BIMOJI_CUSTOM"]))
        self.addCleanup(fit.j.pw.stop)
        self.addCleanup(fit.j.browser.close)
        rows = load(WINDOWS_CATALOG)
        with tempfile.TemporaryDirectory() as folder:
            for char in "氏候":
                row = rows[char]
                path = Path(folder)/f"{char}.json"
                path.write_text(json.dumps(dict(input=route_id(row), before=row["score"],
                                                row=row, stages=[])), encoding="utf8")
                task = path, 716000, 500, 99.95, 0, char == "候"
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
