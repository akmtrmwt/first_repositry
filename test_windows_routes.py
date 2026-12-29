import csv
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import windows_routes as w
from diagnose_asai import baseline


class WindowsRoutesTests(unittest.TestCase):
    def test_custom_route_keeps_site_score(self):
        row = w.load(w.WINDOWS_CATALOG)["氏"]
        self.assertTrue(w.uses_custom_model(row))
        self.assertIs(w.evaluate(None, row, None, True), row)
        self.assertTrue(w.uses_custom_model(dict(row, paths=[[[10, 10], [30, 30]]])))
        self.assertFalse(w.uses_custom_model(dict(row, char="民")))

    def test_export_and_read(self):
        ref = baseline()["images"]["ref"]
        handle = Mock()
        handle.evaluate.return_value = w.pack(ref)
        with tempfile.TemporaryDirectory() as folder, patch.object(w, "CHARS", "浅"):
            path = Path(folder) / "refs.zip"
            with patch.object(w.platform, "system", return_value="Linux"):
                with self.assertRaises(ValueError):
                    w.export_refs(handle, "156", path)
            with patch.object(w.platform, "system", return_value="Windows"):
                w.export_refs(handle, "161", path)
            refs, env = w.read_refs(path)
            self.assertEqual(refs["浅"], ref)
            self.assertEqual(env["chromium"], "161")
            with patch.object(w, "HASH", "wrong"):
                with self.assertRaises(ValueError):
                    w.read_refs(path)

    def test_target98_selects_from_rescored_windows_routes(self):
        row = dict(w.load()["木"], score=99)
        handle = Mock()
        pinned = handle.evaluate_handle.return_value
        with patch.object(w, "measure", side_effect=[{"score": 97.6}, {"score": 98.03}]), \
                patch.object(w, "target98", return_value=dict(row, score=98.03)) as search:
            result = w.evaluate(handle, row, baseline()["images"]["ref"], True, target=98)
        search.assert_called_once_with(pinned, dict(row, score=97.6))
        self.assertEqual(result["score"], 98.03)

    def test_rescore_before_selection(self):
        row = dict(w.load()["木"], score=99)
        handle = Mock()
        pinned = handle.evaluate_handle.return_value
        with patch.object(w, "measure", return_value={"score": 94}), \
                patch.object(w, "target97", side_effect=lambda h, r: r) as search:
            result = w.evaluate(handle, row, baseline()["images"]["ref"], True)
        self.assertEqual(result["score"], 94)
        search.assert_called_once_with(pinned, result)
        pinned.dispose.assert_called_once()
        self.assertEqual(row["score"], 99)


class DuelCatalogTests(unittest.TestCase):
    def test_defaults_and_windows_routes(self):
        import site_catalog as catalog
        from site_routes import estimate

        with patch.object(catalog.sys, "platform", "linux"):
            self.assertEqual(catalog.duel_catalog(), catalog.CATALOG)
        with patch.object(catalog.sys, "platform", "win32"):
            self.assertEqual(catalog.duel_catalog(), catalog.WINDOWS_CATALOG)
            rows = catalog.load(catalog.duel_catalog())
        self.assertEqual("".join(rows), w.CHARS)
        with (w.ROOT/"docs/windows-rules6.csv").open(encoding="utf-8-sig") as f:
            baseline = {x["char"]: float(x["official"]) for x in csv.DictReader(f)}
        for char, row in rows.items():
            speed, seconds = estimate(row["paths"], speed=catalog.DUEL_SPEED)
            self.assertEqual(speed, row["speed"], char)
            self.assertEqual(round(seconds, 3), row["seconds"], char)
            self.assertEqual(speed, 570, char)
            self.assertLessEqual(seconds, 9, char)
            self.assertLessEqual(row["lines"], catalog.MAX_DUEL_STROKES, char)
            self.assertLessEqual(row["points"], 500, char)
            self.assertGreaterEqual(row["score"], 99.50, char)
            self.assertGreaterEqual(row["score"], baseline[char], char)
