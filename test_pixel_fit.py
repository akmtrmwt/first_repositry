import json
from pathlib import Path
import unittest

import joint_routes as j
from pixel_fit import solve, skeleton


class PixelTest(unittest.TestCase):
    @unittest.skipUnless(Path("runs/windows/refs.zip").exists() and Path("runs/model.woff2").exists(),
                         "Windows references and site font required")
    def test_tei(self):
        row = json.loads(Path("docs/tei-start.json").read_text(encoding="utf8"))["row"]
        j.init(Path("runs/model.woff2"), Path("runs/windows/refs.zip"))
        self.addCleanup(j.pw.stop)
        self.addCleanup(j.browser.close)
        ref = j.models["停"]
        h = j.bind(j.render, "停", ref)
        result = solve(h, row, skeleton(ref), [.24, .45])
        first, last = result["history"][0], result["history"][-1]
        self.assertEqual(first["errors"], first["missing"] + first["extra"])
        self.assertLess(last["errors"], first["errors"])
        self.assertGreater(last["score"], first["score"])
        self.assertLessEqual(result["row"]["seconds"], 9)
        self.assertLessEqual(result["row"]["points"], 500)
