import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from pass995 import cohort, fit
from site_catalog import WINDOWS_CATALOG, load


class Pass995Test(unittest.TestCase):
    def test_cohort(self):
        rows = {c: dict(char=c, score=s) for c,s in zip("丁氏一木", [99.49,99,99.50,99.01])}
        self.assertEqual([r["char"] for r in cohort(rows)], ["木", "丁"])

    def test_stop_and_resume(self):
        import tempfile
        import joint_routes as j
        from unittest.mock import Mock
        base = dict(load(WINDOWS_CATALOG)["木"], score=99.40)
        handle = Mock()
        handle.evaluate.return_value = [[[1, 1], [2, 2]]]
        with tempfile.TemporaryDirectory() as folder, patch.object(j, "bind", return_value=handle), \
                patch.object(j, "models", {"木": {}}, create=True), \
                patch.object(j, "render", None, create=True), \
                patch("pass995.check", return_value=dict(base, score=99.50)):
            args = SimpleNamespace(out=Path(folder), band=None, rounds=5)
            result = fit((base, args))
            self.assertEqual(result["row"]["score"], 99.50)
            self.assertEqual(fit((base, args)), result)
            handle.evaluate.assert_called_once()
            with self.assertRaises(ValueError):
                fit((dict(base, speed=285), args))
