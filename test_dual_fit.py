import json
from pathlib import Path
import unittest

from dual_fit import improves


class DualFitTest(unittest.TestCase):
    def test_acceptance(self):
        base = dict(score=99.47, layout=99.47005, agreement=99.4716)
        better = dict(score=99.47, layout=99.478, agreement=99.479)
        self.assertTrue(improves(better, base))
        for key in base:
            self.assertFalse(improves(dict(better, **{key: base[key]-.001}), base))
        for key in ("layout", "agreement"):
            self.assertFalse(improves(dict(better, **{key: base[key]}), base))

    def test_tei_history(self):
        result = json.loads(Path("docs/tei-dual.json").read_text(encoding="utf8"))
        history = result["history"]
        self.assertEqual(result["priority"], [7, 2, 1, 3])
        self.assertGreater(len(history), 1)
        for a, b in zip(history, history[1:]):
            self.assertTrue(improves(b, a))
        self.assertEqual(result["row"]["score"], history[-1]["score"])
        self.assertGreater(history[-1]["score"], history[0]["score"])
