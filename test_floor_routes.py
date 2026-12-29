import os
from pathlib import Path
import shutil
import unittest
from unittest.mock import patch

from playwright.sync_api import sync_playwright

from floor_checkpoint import verified
from floor_routes import choose, targets, TARGET
from inverse_batch import cohort
from joint_routes import SEARCH
from local_score import renderer
from site_catalog import DUEL_SPEED, WINDOWS_CATALOG, load, route_id
from windows_routes import bind, read_refs


class FloorTests(unittest.TestCase):
    def test_exclude_threshold(self):
        rows = {c: dict(char=c, score=v) for c, v in zip("美口討", [99.49, 99.50, 99.72])}
        self.assertEqual(cohort(rows, 0, TARGET), [rows["美"]])

    def test_higher_goal_starts_with_closest_routes(self):
        rows = {c: dict(char=c, score=v) for c, v in zip("羽美口討", [99.5, 99.69, 99.70, 99.72])}
        self.assertEqual(targets(rows, 99.7), [rows["美"], rows["羽"]])
        self.assertFalse(targets(rows, 99.5))

    @patch("floor_routes.check")
    def test_replay_overrides_search_and_falls_back(self, check):
        old = dict(char="討", score=99.36, paths=[[[10,10],[12,12]]])
        candidates = [dict(value=99.45, paths=[]), dict(value=99.54, paths=[])]
        better = dict(old, score=99.44)
        check.side_effect = [None, better, dict(old, score=99.35), dict(old)]
        self.assertIs(choose(None, old, candidates), better)
        self.assertIs(choose(None, old, candidates), old)

    def test_replay_proof_binds_route_and_score(self):
        row = load(WINDOWS_CATALOG)["討"]
        state = dict(row=row, input=route_id(row), before=row["score"])
        proof = ("討", route_id(row), row["score"])
        self.assertIs(verified(row, state, proof), row)
        self.assertIs(verified(row, state, None), row)
        with self.assertRaises(ValueError):
            verified(row, dict(state, row=dict(row, points=row["points"]-1)), None)
        for bad in [("討", "stale", row["score"]), ("討", proof[1], 0)]:
            with self.assertRaises(ValueError):
                verified(row, state, bad)

    @unittest.skipUnless(os.getenv("BIMOJI_REFS") and os.getenv("BIMOJI_FONT"),
                         "requires Windows references and site font")
    def test_alignment_is_deterministic_and_keeps_bounds(self):
        refs, _ = read_refs(Path(os.environ["BIMOJI_REFS"]))
        r = load(WINDOWS_CATALOG)["保"]
        with sync_playwright() as pw:
            b = pw.chromium.launch(executable_path=shutil.which("chromium"))
            h = bind(renderer(b, Path(os.environ["BIMOJI_FONT"])), "保", refs["保"])
            params = dict(char="保", paths=r["paths"], variant=98800, timed=True,
                          joint=True, budget=True, speed=DUEL_SPEED, limit=9,
                          align=120, cells=True, reuseCanvas=True)
            candidate = h.evaluate(SEARCH, params)
            self.assertEqual(candidate, h.evaluate(SEARCH, params))
            from optimize_ki import samples
            def bounds(paths):
                return h.evaluate("""(f,d)=>{
                    const {bounds,origin}=f({...d,pathOnly:true}).path;
                    return [bounds,origin];
                }""", samples(paths, DUEL_SPEED, char="保"))
            self.assertEqual(bounds(candidate), bounds(r["paths"]))
            b.close()
