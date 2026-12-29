import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import joint_routes as j
from focus997 import cohort, optimize
from site_catalog import WINDOWS_CATALOG, load


class FocusTest(unittest.TestCase):
    def test_band(self):
        rows = {c: dict(char=c, score=s, points=n) for n, (c,s) in enumerate(
            zip("一二三四五", [99.44,99.45,99.49,99.50,99.70]))}
        self.assertEqual([r["char"] for r in cohort(rows)], ["二","三"])

    def test_continue_past_995_and_resume(self):
        base = dict(load(WINDOWS_CATALOG)["父"], score=99.48)
        h = Mock()
        h.evaluate.return_value = [[[2, 3], [2, 5]]]
        trials = [dict(base, score=s) for s in (99.50, 99.49, 99.70)]
        with tempfile.TemporaryDirectory() as tmp, patch.object(j, "bind", return_value=h), \
                patch.object(j, "render", None, create=True), \
                patch.object(j, "models", {"父": {}}, create=True), \
                patch("focus997.check", side_effect=trials):
            args = SimpleNamespace(out=Path(tmp), passes=2, rounds=3)
            first = optimize((base, args))
            self.assertEqual(first["history"], [99.50, 99.50])
            args.passes = 8
            last = optimize((base, args))
            self.assertEqual(last["history"], [99.50, 99.50, 99.70])
            self.assertEqual(h.evaluate.call_count, 3)
            self.assertEqual(last["row"]["score"], 99.70)
            with self.assertRaises(ValueError):
                optimize((dict(base, speed=285), args))
