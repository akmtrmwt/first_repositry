import csv
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np
from playwright.sync_api import sync_playwright

from audit_duel import compare
from draw import trajectory
from fold_routes import alternatives, fold, improve
from local_score import mouse_widths, renderer, replay
from optimize_site import SEARCH, optimize, refine_97
from refine_low import improve as improve_low, merge, subdivide, target97
from site_catalog import ROOT, CHARS, TIMED_WIDTH, check_font, duel_catalog, load, route_id, validate
from site_routes import build, estimate, measure, trace


class SiteTest(unittest.TestCase):
    def test_whole_catalog(self):
        rows = load()
        self.assertEqual(len(rows), 1068)
        self.assertEqual("".join(rows), CHARS)
        self.assertNotIn("鬱", rows)
        for char, row in rows.items():
            speed, seconds = estimate(row["paths"])
            self.assertEqual(speed, row["speed"], char)
            self.assertEqual(round(seconds, 3), row["seconds"], char)
            self.assertLess(seconds, 10, char)
            self.assertGreaterEqual(row["score"], 97, char)

    def test_audit(self):
        report = dict(rounds=[dict(index=1, char="敵", status="clicked"),
                              dict(index=2, char="乳", status="auto")],
                      scores=["1字目「敵」 自分 89.20点、相手 67.00点",
                              "2字目「乳」 自分 83.48点、相手 36.67点", None])
        rows = list(compare(report, {"敵": 89.2}))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][-1], 0)

        report["rounds"][0]["predicted"] = 95.2
        self.assertEqual(next(compare(report, {"敵": 89.2}))[-1], -6)

    def test_current_route_audit(self):
        row = dict(paths=[[[1, 2], [3, 4]]], speed=285, score=97.5)
        entry = dict(index=1, char="首", predicted=90.55, status="clicked")
        report = dict(rounds=[entry], scores=["1字目「首」 自分 97.50点"])
        current = {"首": row}
        self.assertEqual(list(compare(report, {}, current)), [])
        entry["route_id"] = route_id(row)
        self.assertEqual(next(compare(report, {}, current))[-1], 0)
        for change in (dict(speed=286), dict(paths=[[[1, 2], [4, 4]]])):
            self.assertEqual(list(compare(report, {}, {"首": dict(row, **change)})), [])

    def test_low_shard_guards(self):
        rows = load()
        low = dict(rows["首"], score=95)
        original = {"首": low, "木": rows["木"]}
        with tempfile.TemporaryDirectory() as folder:
            shard = Path(folder)/"low.jsonl"
            shard.write_text(json.dumps(low), encoding="utf8")
            self.assertEqual(merge(original, [shard]), original)
            with self.assertRaises(ValueError):
                merge(original, [shard, shard])
            with self.assertRaises(ValueError):
                merge(original, [])
            for invalid in [dict(low, score=94), rows["木"]]:
                shard.write_text(json.dumps(invalid), encoding="utf8")
                with self.assertRaises(ValueError):
                    merge(original, [shard])

    def test_low_limit_inclusive(self):
        saved = load()
        rows = {"認": dict(saved["認"], score=95.99), "木": dict(saved["木"], score=96)}
        with tempfile.TemporaryDirectory() as folder:
            shard = Path(folder)/"band.jsonl"
            shard.write_text(json.dumps(rows["認"]), encoding="utf8")
            self.assertEqual(merge(rows, [shard], limit=95.99), rows)
            with self.assertRaises(ValueError):
                merge(rows, [shard])
            with self.assertRaises(ValueError):
                merge(rows, [shard], limit=96)

    def test_target97(self):
        row = dict(score=96.48, paths=[[[30, 10], [30, 40]]])
        goal = dict(row, score=97)
        with patch("refine_low.improve", side_effect=[row, goal]) as search:
            self.assertIs(target97(None, row), goal)
            self.assertEqual(search.call_count, 2)
            self.assertEqual(search.call_args.kwargs["variant"], 1)
            self.assertEqual(len(search.call_args.kwargs["initial"][0]), 4)

    def test_target97_retry_budget(self):
        row = dict(score=96.99, paths=[[[20, 25], [35, 25]]])
        with patch("refine_low.improve", return_value=row) as search:
            self.assertIs(target97(None, row), row)
            self.assertEqual([c.kwargs.get("variant", 0) for c in search.call_args_list],
                             list(range(10)))

    def test_subdivide(self):
        line = [[30, 10], [30, 40], [35, 40]]
        row = dict(paths=[line])
        with patch("refine_low.improve", return_value=row) as search:
            self.assertIs(subdivide(None, row), row)
            dense = search.call_args.kwargs["initial"]
            self.assertEqual(dense, [[[30, 10], [30, 20], [30, 30], [30, 40], [35, 40]]])
            self.assertEqual(len(row["paths"][0]), 3)

    def test_score_sheet(self):
        rows = load()
        with (ROOT/"docs/site-scores.csv").open(encoding="utf8", newline="") as f:
            sheet = list(csv.DictReader(f))
        self.assertEqual([r["char"] for r in sheet], list(rows))
        for record in sheet:
            row = rows[record["char"]]
            self.assertEqual(record, {k: str(v) for k, v in row.items() if k != "paths"})

    def test_low_final_scoring(self):
        row = dict(char="首", paths=[[[10, 10], [20, 10]]], speed=285, score=95)
        handle = Mock()
        handle.evaluate.return_value = [[[10, 10], [21, 10]]]
        with patch("refine_low.measure", return_value=dict(score=94)):
            self.assertIs(improve_low(handle, row), row)
        self.assertTrue(handle.evaluate.call_args.args[1]["timed"])
        handle.evaluate.return_value = [[[1, 1], [99, 99]]]*6
        with patch("refine_low.measure") as measure_mock:
            self.assertIs(improve_low(handle, row), row)
            measure_mock.assert_not_called()

    def test_search_threshold(self):
        row = load()["一"]
        handle = Mock()
        self.assertIs(optimize(handle, row), row)
        handle.evaluate.assert_not_called()
        boundary = dict(row, score=95)
        with patch("optimize_site.search", return_value=row) as search:
            self.assertIs(optimize(handle, boundary), row)
            search.assert_called_once_with(handle, boundary, row["paths"], 40)

    def test_refine_97_band(self):
        handle = Mock()
        with patch("optimize_site.search") as search:
            for score in (95.99, 97, 99.12):
                row = dict(score=score)
                self.assertIs(refine_97(handle, row), row)
            search.assert_not_called()
            for score in (96, 96.99):
                row = dict(score=score, paths=[])
                search.return_value = dict(score=97)
                refine_97(handle, row)
                search.assert_called_with(handle, row, row["paths"], 40, fine=True)

    def test_refine_only_95_band(self):
        handle = Mock()
        with patch("optimize_site.search", return_value=dict(score=97)) as search:
            for score in (94.99, 96, 96.99, 97):
                row = dict(score=score)
                self.assertIs(refine_97(handle, row, band=95), row)
            search.assert_not_called()
            for score in (95, 95.99):
                row = dict(score=score, paths=[])
                refine_97(handle, row, band=95)
                search.assert_called_with(handle, row, row["paths"], 40, fine=True)

    def test_95_near_goal(self):
        row = dict(score=95.3, paths=["original"])
        handle = Mock()
        for score, calls in ((96.79, 2), (96.8, 3), (96.99, 3), (97, 2)):
            second = dict(score=score, paths=["second"])
            with patch("optimize_site.search", side_effect=[row, second, row]) as search:
                self.assertIs(refine_97(handle, row, band=95), second)
                self.assertEqual(search.call_count, calls)
                if calls == 3:
                    search.assert_called_with(handle, row, second["paths"], 40, fine=True)

    def test_retry_uses_best_paths_and_original_budget(self):
        row = dict(score=96.1, paths=["original"])
        first = dict(score=96.8, paths=["improved"])
        handle = Mock()
        with patch("optimize_site.search", side_effect=[first, row]) as search:
            self.assertIs(refine_97(handle, row), first)
            search.assert_called_with(handle, row, first["paths"], 40, fine=True, restart=True)

    def test_fine_rejects_slow_or_lower(self):
        row = dict(load()["一"], score=96.5, seconds=1.0)
        handle = Mock()
        handle.evaluate.return_value = [[[20, 50], [80, 50]]]
        with patch("optimize_site.measure") as measure:
            for score, seconds in ((96.5, 1), (96.1, 1), (97.9, 1.51)):
                measure.return_value = dict(score=score, seconds=seconds, speed=285, lines=1)
                self.assertIs(refine_97(handle, row), row)

    def test_fold_geometry(self):
        for line in ([[10, 50], [90, 50]], [[50, 10], [50, 90]],
                     [[10, 10], [50, 50], [90, 90]]):
            points = np.array(fold(line, 2))
            self.assertEqual(points.shape, (16, 2))
            np.testing.assert_allclose(points[[0, -1]].mean(axis=0), line[0])
            np.testing.assert_allclose(points[[7, 8]].mean(axis=0), line[-1])
            self.assertAlmostEqual(np.linalg.norm(points[0]-points[-1]), 2, delta=.015)

    def test_fold_options(self):
        paths = [[[10, 10], [20, 10]], [[10, 20], [20, 35], [30, 20]],
                 [[30, 20], [30, 40]], [[10, 90], [19, 90]]]
        groups = [option["indices"] for option in alternatives(paths)]
        self.assertEqual(groups, [[0], [2], [0, 2]]*2)
        self.assertFalse(list(alternatives([[[10, 50], [90, 50]]]*8)))

    def test_fold_filtered_by_score(self):
        row = dict(char="乙", paths=[[[10, 50], [90, 50]]], score=97, source="auto")
        handle = Mock()
        handle.evaluate.return_value = [fold(row["paths"][0], 2)]
        with patch("fold_routes.measure", return_value=dict(score=97)):
            self.assertIs(improve(handle, row), row)
        handle.evaluate.return_value = None
        self.assertIs(improve(handle, row), row)

    def test_folded_numerals(self):
        rows = load()
        handle = Mock()
        for char, count in zip("二三十", (2, 3, 2)):
            row = rows[char]
            self.assertEqual(row["lines"], count)
            self.assertGreaterEqual(row["score"], 99)
            self.assertEqual(row["source"], "fold")
            self.assertIs(improve(handle, row), row)
        handle.evaluate.assert_not_called()

    def test_ichi_return(self):
        row = load()["一"]
        self.assertGreaterEqual(row["score"], 99)
        self.assertEqual(row["lines"], 1)
        xs = [x for x, _ in row["paths"][0]]
        self.assertLess(max(xs[0], xs[-1]), 25)
        self.assertGreater(max(xs), 75)

    def test_site_lookup(self):
        with self.assertRaises(ValueError):
            trajectory("鬱", 1, 0, 0, profile="site")
        paths = trajectory("字", 1, 0, 0, profile="site")
        self.assertEqual(len(paths), load(duel_catalog())["字"]["lines"])
        self.assertTrue(all(0 < v < 1 for line in paths for point in line for v in point))

    def test_graph(self):
        cross = np.zeros((128, 128))
        cross[62:66, 12:116] = 1
        cross[12:116, 62:66] = 1
        self.assertEqual(len(trace(cross)), 2)
        ring = np.zeros_like(cross)
        ring[15:110, 20:107] = 1
        ring[21:104, 26:101] = 0
        self.assertGreaterEqual(len(trace(ring)[0]), 4)
        with self.assertRaises(ValueError):
            trace(np.zeros_like(cross))

    def test_guards(self):
        with self.assertRaises(ValueError):
            check_font(Path(__file__))
        row = dict(char="字", lines=1, paths=[[[50, 51], [60, 60]]],
                   score=97, seconds=2, speed=285)
        for change in [dict(char="鬱"), dict(seconds=10), dict(speed=0),
                       dict(paths=[[[12, 12], [12, 12]]]), dict(lines=2)]:
            with self.assertRaises(ValueError):
                validate(dict(row, **change))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"rows.jsonl"
            for copies in (1, 2):
                path.write_text((json.dumps(row)+"\n")*copies)
                with self.assertRaises(ValueError):
                    load(path)

    def test_timed_width(self):
        data = dict(char="字", mode="timed", strokes=[[dict(x=.2, y=.5, t=1),
                                                       dict(x=.6, y=.5, t=400)]])
        handle = Mock()
        handle.evaluate.side_effect = RuntimeError("stop before scoring")
        with self.assertRaises(RuntimeError):
            replay(handle, data, rebuild=True)
        self.assertEqual(handle.evaluate.call_args.args[1]["strokes"][0],
                         mouse_widths(data["strokes"][0], TIMED_WIDTH))
        with self.assertRaises(ValueError):
            replay(handle, dict(data, char="鬱"), rebuild=True)

    @unittest.skipUnless(os.getenv("BIMOJI_FONT"), "set BIMOJI_FONT")
    def test_rebuild(self):
        font = Path(os.environ["BIMOJI_FONT"])
        check_font(font)
        with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
            output = Path(folder)/"subset.jsonl"
            handle = renderer(browser, font)
            build(handle, "字一宙", output)
            expected = [89.20, 83.48, 80.98, 95.39, 79.46, 88.37, 90.29, 79.86, 94.81, 96.27]
            baseline = json.loads((ROOT/"fixtures/duel-baseline.json").read_text(encoding="utf8"))
            for char, points in zip("敵乳将略辛営電興矢判", expected, strict=True):
                result = measure(handle, char, baseline[char])
                self.assertEqual(result["score"], points, char)
            saved = load()
            for row in map(json.loads, output.read_text().splitlines()):
                initial = optimize(handle, row)
                previous = refine_97(handle, initial)
                refined = refine_97(handle, previous, band=95)
                folded = improve(handle, refined)
                final = target97(handle, folded) if folded["score"] < 97 else folded
                self.assertEqual(final, saved[row["char"]])
            for char in "首飲忠古在":
                row = saved[char]
                proxy = handle.evaluate(SEARCH, dict(char=char, paths=row["paths"],
                                                     timed=True, inspect=True))
                self.assertAlmostEqual(proxy, row["score"], delta=.02, msg=char)
            for char in "二三十":
                row = saved[char]
                report = {}
                actual = measure(handle, char, row["paths"], report=report)
                self.assertEqual(actual["score"], row["score"])
                self.assertEqual(report["branch"], "layout")
                loss = sum(v for k, v in report.items() if k.endswith("_loss") and k != "worst_cell_loss")
                self.assertAlmostEqual(100 - loss, actual["score"])
            browser.close()
