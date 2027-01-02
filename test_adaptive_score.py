import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from xml.etree.ElementTree import fromstring

from adaptive_score import (AdaptiveScore, CHROME_HAND_CATALOG, box, handwriting, load_handwriting,
                            shape_for_target, timed_handwriting, valid_choice)
from duel import DUEL, main, play, session
from handwriting_sheet import sheet, steps
from tor_duel import Page
from optimize_ki import samples
from site_catalog import CHARS, WINDOWS_CATALOG, route_id, validate


class AdaptiveTest(unittest.TestCase):
    def test_win_rate(self):
        state = AdaptiveScore(90, win_rate=82)
        for verdict, expected in zip(["勝ち！", "負け", "引き分け", "中止", "不明", "負け"],
                                     [89.55, 91.60, 91.60, 91.60, 91.60, 93.65]):
            state.record(verdict)
            self.assertEqual(state.target, expected)
        for initial, result, expected in [(99, "負け", 99.95), (0.1, "勝ち", 0)]:
            state = AdaptiveScore(initial, win_rate=82)
            state.record(result)
            self.assertEqual(state.target, expected)
        for rate in [0, 100]:
            with self.assertRaises(ValueError):
                AdaptiveScore(win_rate=rate)

    def test_win_rate_balance(self):
        state = AdaptiveScore(85, win_rate=82)
        for _ in range(9):
            state.record("負け")
            for _ in range(4):
                state.record("勝ち")
        for _ in range(5):
            state.record("勝ち")
        self.assertEqual(state.target, 85)

    def test_custom_start_adjusts_after_three_games(self):
        state = AdaptiveScore(82.5)
        for result in ("負け", "勝ち", "負け"):
            state.record(result)
        self.assertEqual(state.target, 85.5)
        for _ in range(3):
            state.record("勝ち")
        self.assertEqual(state.target, 83.5)

    @patch("duel.data_dir", return_value=Path("unused"))
    @patch("duel.load_handwriting", return_value={})
    @patch("duel.browser_page")
    @patch("duel.run_series")
    @patch("duel.session")
    def test_adaptive_cli(self, practice, series, browser, load, data_dir):
        for options, expected, call in [
                (["--series", "--adaptive", "--matches", "1"], 75, series),
                (["--series", "--browser", "chrome", "--adaptive", "82.5"], 82.5, series),
                (["--series", "--adaptive", "85", "--win-rate", "82"], 85, series),
                (["--practice-once", "--adaptive", "0"], 0, practice),
                (["--practice-once", "--adaptive", "99.95"], 99.95, practice)]:
            with self.subTest(options=options), patch("sys.argv", ["duel.py", *options]):
                main()
                self.assertEqual(call.call_args.kwargs["adaptive"].target, expected)
                self.assertEqual(call.call_args.kwargs["adaptive"].win_rate, 82 if "--win-rate" in options else None)

    @patch("duel.data_dir")
    @patch("sys.stderr")
    def test_invalid_adaptive_cli(self, stderr, data_dir):
        for arg in ("-1", "99.96", "nan", "inf", "abc"):
            with self.subTest(arg=arg), patch("sys.argv", ["duel.py", "--series", "--adaptive", arg]):
                with self.assertRaises(SystemExit) as error:
                    main()
                self.assertEqual(error.exception.code, 2)
        data_dir.assert_not_called()

    def test_sliding_window(self):
        state = AdaptiveScore()
        for verdict, expected in zip(
                ["負け", "負け", "対戦中止", "勝ち！", "負け", "勝ち！", "勝ち！", "勝ち！", "勝ち！"],
                [75, 75, 75, 78, 81, 81, 81, 79, 77]):
            state.record(verdict)
            self.assertEqual(state.target, expected)

    def test_first_three_wins(self):
        state = AdaptiveScore()
        for expected in [75, 75, 73]:
            state.record("勝ち！")
            self.assertEqual(state.target, expected)

    def test_draw_and_bounds(self):
        state = AdaptiveScore()
        for result in ["負け", "引き分け", "不明", "負け"]:
            state.record(result)
        self.assertEqual(state.target, 78)
        for _ in range(50):
            state.record("負け")
        self.assertEqual(state.target, 99.95)
        for _ in range(60):
            state.record("勝ち！")
        self.assertEqual(state.target, 0)
        self.assertEqual(AdaptiveScore().target, 75)

    def test_shape(self):
        with WINDOWS_CATALOG.open(encoding="utf8") as f:
            row = json.loads(next(f))
        original = route_id(row)
        for target in (60, 65, 58, 75, 90, 99.95):
            result = shape_for_target(row, target)
            validate(result)
            if target <= 90:
                self.assertAlmostEqual(result["score"], target, delta=3)
            self.assertNotEqual(route_id(result), original)
            self.assertNotIn("bend", result)
            self.assertEqual(result["source"], "handwriting")
            self.assertEqual(route_id(row), original)

    def test_straight_axes_and_single_sweep(self):
        rows = load_handwriting()
        for target in (0, 58, 60, 65, 73, 75, 80, 90, 99.95):
            for c, count in zip("一二三十", (1, 2, 3, 2)):
                result = shape_for_target(rows[c], target)
                self.assertEqual(result["lines"], count)
                for i, line in enumerate(result["paths"]):
                    axis = int(c == "十" and i == 1)
                    self.assertEqual(line[0][1-axis], line[-1][1-axis])
                    self.assertTrue(all(a[axis] < b[axis] for a, b in zip(line, line[1:])))

    def test_table_preserves_all_strokes_and_limits(self):
        rows = load_handwriting()
        self.assertEqual(set(rows), set(CHARS))
        for c, row in rows.items():
            result = shape_for_target(row, AdaptiveScore().target)
            self.assertEqual(len(row["handwriting"][0]), result["lines"], c)
            for coordinate in box(result["paths"])[:2]:
                self.assertAlmostEqual(coordinate, 50, delta=.001, msg=c)
            strokes = samples(result["paths"], result["speed"], char=c)["strokes"]
            self.assertEqual(sum(map(len, strokes)), result["points"], c)
            self.assertLessEqual(result["points"], 500, c)
            self.assertLessEqual(result["seconds"], 9, c)
            self.assertTrue(320 <= result["speed"] <= 570, c)

    def test_chrome_writing_order_and_limits(self):
        rows = load_handwriting(CHROME_HAND_CATALOG)
        for char, count in zip("一二三十木本口日田持紅", (1, 2, 3, 2, 4, 5, 3, 4, 5, 9, 9)):
            self.assertEqual(len(rows[char]["handwriting"][0]), count, char)
        for char, row in rows.items():
            for target in range(60, 81):
                gap = min(abs(v[1]-target) for v in row["handwriting"][1])
                self.assertLessEqual(gap, 2, (char, target))
        for target in (73, 75, 80):
            horizontal, vertical, left, right = shape_for_target(rows["木"], target)["paths"]
            self.assertLess(horizontal[0][0], horizontal[-1][0])
            self.assertLess(vertical[0][1], vertical[-1][1])
            self.assertGreater(left[0][0], left[-1][0])
            self.assertLess(right[0][0], right[-1][0])
            for char, row in rows.items():
                result = shape_for_target(row, target)
                self.assertEqual(result["lines"], len(row["handwriting"][0]), char)
                self.assertLessEqual(result["points"], 500, char)
                self.assertLessEqual(result["seconds"], 9, char)
                self.assertEqual(result["source"], "handwriting")
                self.assertLessEqual(abs(result["score"]-target), 2, (char, target))

    def test_chrome_target_routes(self):
        rows = load_handwriting(CHROME_HAND_CATALOG)
        for c, count in (("示", 5), ("氏", 4)):
            for t in range(85, 96):
                result = shape_for_target(rows[c], t)
                self.assertEqual(result["lines"], count)
                self.assertEqual(result["source"], "handwriting")
                self.assertLessEqual(abs(result["score"] - t), 2)
                self.assertIn("hand_target", result)
        for c, row in rows.items():
            options = row["target_routes"]
            bands = [options[str(t)] for t in range(85, 96, 2)]
            self.assertEqual(len({r[1] for r in bands}), 6, c)
            for style, _, _, paths in bands:
                result = timed_handwriting(c, paths, style)
                self.assertIsNotNone(result, c)
                self.assertEqual(result["lines"], len(row["handwriting"][0]), c)
                self.assertLessEqual(result["points"], 500)
                self.assertLessEqual(result["seconds"], 9)
            best = min(abs(v[1] - 90) for v in options.values())
            self.assertEqual(abs(shape_for_target(row, 90)["score"] - 90), best, c)
        self.assertNotIn("hand_target", shape_for_target(load_handwriting()["示"], 90))

    def test_invalid_form(self):
        for choice in ([1, 75, -1], [1, 75, 4096], [1, 75, 1.5], [1, 75, 0, 0]):
            self.assertFalse(valid_choice(choice))

    def test_legacy_table_rejected(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"old.json"
            path.write_text(json.dumps({c: ["old-route", [[0, 60]]] for c in CHARS}))
            with self.assertRaises(ValueError):
                load_handwriting(path)
        self.assertIsNone(handwriting("木", [[[0, 0], [10, 10]]]*81, 0))

    def test_steps_match_mouse_presses(self):
        rows = load_handwriting()
        preview = fromstring(sheet(rows, "一木", [60, 65]))
        self.assertEqual(len(preview.findall("{*}g")), 4)
        guide = fromstring(steps(rows["木"], 60))
        self.assertEqual(len(guide.findall(".//{*}circle")), 4)
        for i, group in enumerate(guide.findall("{*}g")):
            self.assertEqual(len(group.findall("{*}path")), i+1)

    def test_tor_receives_handwriting_route(self):
        page = Mock(spec=Page)
        page.locator.return_value.is_visible.side_effect = [False, True]
        page.locator.return_value.all_text_contents.return_value = []
        report = dict(rounds=[], target=AdaptiveScore().target)
        rows = load_handwriting()
        with patch("duel.current", return_value=dict(index=1, char="二", left=10)):
            self.assertTrue(play(page, rows, report))
        actual = page.draw_route.call_args.args[1]
        entry, = report["rounds"]
        self.assertEqual(actual["source"], "handwriting")
        self.assertEqual(entry["strokes"], 2)
        self.assertEqual(entry["hand_style"], actual["style"])
        self.assertEqual(entry["route_id"], route_id(actual))
        self.assertEqual(entry["predicted"], actual["score"])

    def test_series(self):
        page = Mock(url=DUEL)
        results = iter(["負け", "勝ち！", "負け", "勝ち！"])
        targets = []

        def match(page, rows, report, *args):
            targets.append(report["target"])
            report.update(result=next(results), total="", rating="")
            return True

        with TemporaryDirectory() as temp, patch("duel.lobby"), patch("duel.enter_match", match):
            session(page, {}, Path(temp), series=True, matches=4, adaptive=AdaptiveScore())
            self.assertEqual(targets, [75, 75, 75, 78])
            last = sorted(Path(temp).glob("matches/*/result.json"))[-1]
            self.assertEqual(json.loads(last.read_text(encoding="utf8"))["next_target"], 78)
