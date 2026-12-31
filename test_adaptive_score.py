import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from adaptive_score import AdaptiveScore, box, shape_for_target
from duel import DUEL, session
from optimize_ki import samples
from site_catalog import WINDOWS_CATALOG, route_id, validate


class AdaptiveTest(unittest.TestCase):
    def test_sliding_window(self):
        state = AdaptiveScore()
        for verdict, expected in zip(
                ["負け", "負け", "対戦中止", "勝ち！", "負け", "勝ち！", "勝ち！", "勝ち！", "勝ち！"],
                [60, 60, 60, 65, 70, 70, 70, 68, 66]):
            state.record(verdict)
            self.assertEqual(state.target, expected)

    def test_draw_and_bounds(self):
        state = AdaptiveScore()
        for result in ["負け", "引き分け", "不明", "負け"]:
            state.record(result)
        self.assertEqual(state.target, 65)
        for _ in range(50):
            state.record("負け")
        self.assertEqual(state.target, 99.95)
        for _ in range(60):
            state.record("勝ち！")
        self.assertEqual(state.target, 0)
        self.assertEqual(AdaptiveScore().target, 60)

    def test_shape(self):
        with WINDOWS_CATALOG.open(encoding="utf8") as f:
            row = json.loads(next(f))
        original = route_id(row)
        for target in [60, 65, 58, 90]:
            result = shape_for_target(row, target)
            validate(result)
            self.assertAlmostEqual(result["score"], target, delta=3)
            self.assertNotEqual(box(result["paths"])[2:], box(row["paths"])[2:])
            for before, after in zip(box(row["paths"])[:2], box(result["paths"])[:2]):
                self.assertAlmostEqual(before, after, delta=.001)
            self.assertNotEqual(result["bend"], 0)
            self.assertNotEqual(route_id(result), original)
            strokes = samples(result["paths"], result["speed"])["strokes"]
            self.assertEqual(sum(map(len, strokes)), result["points"])
            self.assertLessEqual(result["points"], 500)
            self.assertLessEqual(result["seconds"], 9)
            self.assertEqual(route_id(row), original)
        self.assertIs(shape_for_target(row, 99.95), row)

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
            self.assertEqual(targets, [60, 60, 60, 65])
            last = sorted(Path(temp).glob("matches/*/result.json"))[-1]
            self.assertEqual(json.loads(last.read_text(encoding="utf8"))["next_target"], 65)
