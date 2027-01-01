import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import layout_fit as fit
from site_catalog import WINDOWS_CATALOG, load, route_id


class PrepareTest(unittest.TestCase):
    def test_native_skeleton_uses_guide_without_changing_reference(self):
        row = load(WINDOWS_CATALOG)["片"]
        mask = fit.np.zeros((128, 128), dtype=fit.np.uint8)
        mask[30:80, 40:46] = 255
        guide = fit.np.roll(mask, 5, axis=1)
        ref = dict(bounds=[20, 180], pixels=mask.copy())
        image = dict(bounds=[20, 180], origin=[100, 20], pixels=fit.base64.b64encode(mask))
        stamps = fit.np.empty((128, 128, 10, 10), dtype=fit.np.uint8)
        with patch.object(fit.j, "models", {"片": ref}, create=True), \
                patch.object(fit, "render_path", return_value=image), \
                patch.object(fit, "fit", create=True), patch.object(fit, "fine_fit"), \
                patch.object(fit, "stamps", stamps, create=True), \
                patch.object(fit, "skeleton_fit") as native:
            fit.propose(None, row, 123, 1, .0001, False, skeleton=True, guide_pixels=guide)
            self.assertEqual(native.call_args.args[4], guide.ctypes.data)
            fit.np.testing.assert_array_equal(ref["pixels"], mask)

    def test_subdivide_exposes_mouse_samples(self):
        line = [[10, 12], [24, 20], [24, 20], [24, 28]]
        expanded = fit.subdivide(line)
        self.assertGreater(len(expanded), len(line))
        self.assertEqual(expanded[0], line[0])
        self.assertEqual(expanded[-1], line[-1])
        original = fit.samples([line], fit.DUEL_SPEED)["strokes"][0]
        split = fit.samples([expanded], fit.DUEL_SPEED)["strokes"][0]
        self.assertEqual(len(original), len(split))
        for a, b in zip(original, split):
            for field in ("x", "y", "t"):
                self.assertAlmostEqual(a[field], b[field])

    def test_restart_rescores_and_retains_best(self):
        old = dict(char="貸", paths=[[[3, 3], [8, 8]]], score=99.53, speed=570)
        seed = dict(old, paths=[[[5, 5], [9, 9]]], score=99.95)
        with tempfile.TemporaryDirectory() as folder, patch.object(fit.j, "bind") as bind, \
                patch.object(fit.j, "render", None, create=True), \
                patch.object(fit.j, "models", {"貸": {}}, create=True), \
                patch.object(fit, "check") as check, patch.object(fit, "propose") as propose:
            path = Path(folder)/"貸.json"
            task = path, 123, 6900, 99.8, 0, False, False, False, seed
            for replay in (None, dict(seed, score=99.28), dict(seed, score=99.81)):
                check.reset_mock()
                propose.reset_mock()
                path.write_text(json.dumps(dict(row=old, stages=[])), encoding="utf8")
                check.return_value = replay
                bind.return_value.evaluate.return_value = seed["paths"]
                expected = max(old["score"], replay["score"] if replay else 0)
                self.assertEqual(fit.improve(task), ("貸", old["score"], expected))
                saved = path.read_bytes()
                self.assertEqual(json.loads(saved)["row"]["score"], expected)
                self.assertEqual(fit.improve(task), ("貸", expected, expected))
                self.assertEqual(path.read_bytes(), saved)
                check.assert_called_once_with(bind.return_value, "貸", seed["paths"])
                self.assertEqual(propose.call_count, 14 if replay and expected < 99.8 else 0)

    def test_split_keeps_verified_best_and_resumes(self):
        old = dict(char="旗", paths=[[[3, 3], [40, 3]]], lines=1, points=470, score=99.66)
        parts = [[[3, 3], [20, 3]], [[20, 3], [40, 3]]]
        with tempfile.TemporaryDirectory() as folder, patch.object(fit.j, "bind"), \
                patch.object(fit.j, "render", None, create=True), \
                patch.object(fit.j, "models", {"旗": {}}, create=True), \
                patch.object(fit, "rank_candidates") as rank, patch.object(fit, "check") as check, \
                patch.object(fit, "propose", return_value=[parts]) as propose:
            path = Path(folder)/"旗.json"
            task = (path, 577219, 7100, 99.8, .02, False, False, False, None,
                    False, False, False, False, False, True)
            for score, rounds in ((None, 0), (99.4, 0), (99.6, 15), (99.82, 0)):
                path.write_text(json.dumps(dict(row=old, stages=[])), encoding="utf8")
                propose.reset_mock()
                rank.side_effect = [{"paths": old["paths"]}, parts]
                check.side_effect = [dict(old, score=99.67),
                                     score and dict(old, score=score, paths=parts, lines=2)]
                expected = max(99.67, score or 0)
                self.assertEqual(fit.improve(task), ("旗", 99.66, expected))
                self.assertTrue(rank.call_args.args[1]["splitStrokes"])
                self.assertEqual(propose.call_count, rounds)
                self.assertEqual(fit.improve(task), ("旗", expected, expected))
            # The overlap search must not be skipped after an ordinary split.
            path.write_text(json.dumps(dict(row=old, stages=[])), encoding="utf8")
            rank.side_effect = [{"paths": old["paths"]}, parts] * 2
            check.side_effect = [old, None, old, dict(old, score=99.81, paths=parts, lines=2)]
            self.assertEqual(fit.improve(task), ("旗", 99.66, 99.66))
            overlap = (*task[:-1], "overlap")
            self.assertEqual(fit.improve(overlap), ("旗", 99.66, 99.81))
            self.assertEqual(rank.call_args.args[1]["splitStrokes"], "overlap")
            self.assertEqual(fit.improve(overlap), ("旗", 99.81, 99.81))

    def test_projection_restores_best_and_checks_split(self):
        old = dict(char="今", paths=[[[3, 3], [9, 3]]], lines=1, points=4, score=99.73)
        split = [[[3, 3], [6, 3]], [[6, 3], [9, 3]]]
        proposed = [[[3, 3], [6, 4]], [[6, 3], [9, 3]]]
        with patch.object(fit, "rank_candidates") as rank, patch.object(fit, "check") as check, \
                patch.object(fit, "propose", return_value=[proposed]) as propose:
            rank.return_value = split
            check.return_value = None
            self.assertIs(fit.refine_projection(None, old, 123, 100, 99.8, .0018, "nodes"), old)
            self.assertEqual(rank.call_args.args[1]["splitStrokes"], "nodes")
            propose.assert_not_called()
            rank.side_effect = [split, proposed]
            check.side_effect = [dict(old, paths=split, score=99.59, lines=2),
                                 dict(old, paths=proposed, score=99.8, lines=2)]
            best = fit.refine_projection(None, old, 123, 100, 99.8, .0018, "expanded")
            self.assertEqual(best["score"], 99.8)
            self.assertTrue(rank.call_args.args[1]["projectAxis"])
            self.assertTrue(propose.call_args.kwargs["project"])
            check.assert_called_with(None, "今", proposed)
            rank.side_effect = None
            rank.return_value = old["paths"]
            check.side_effect = None
            check.return_value = None
            self.assertIs(fit.refine_projection(None, old, 123, 100, 99.8, .0018, "direct"), old)
            self.assertFalse(rank.call_args.args[1]["projectAxis"])

    def test_mixed_projection_uses_full_score_for_acceptance(self):
        old = dict(char="寸", paths=[[[3, 3], [9, 3]]], lines=1, points=4, score=99.75)
        edit = [[[3, 3], [9, 4]]]
        with patch.object(fit, "rank_candidates", return_value=edit) as rank, \
                patch.object(fit, "check", return_value=None) as check, \
                patch.object(fit, "propose", return_value=[edit]) as propose:
            best = fit.refine_projection(None, old, 773323, 100, 99.8, .00183, "mixed")
            self.assertIs(best, old)
            self.assertEqual(propose.call_count, 19)
            for i, call in enumerate(rank.call_args_list):
                params = call.args[1]
                self.assertNotIn("splitStrokes", params)
                self.assertTrue(params["mixMass"])
                self.assertTrue(propose.call_args_list[i].kwargs["mixed"])
                self.assertEqual(params["projectAxis"], i in (0, 1, 4, 5, 8, 9))
            check.assert_called_with(None, "寸", edit)

    def test_scale_seeds_keep_best_replay(self):
        old = dict(char="美", score=99.64, points=499, paths=[[[2, 2], [8, 8]]])
        with patch.object(fit, "rank_candidates") as rank, patch.object(fit, "check") as check, \
                patch.object(fit, "propose") as propose:
            for final, mode in ((99.60, True), (99.81, "wide"), (99.81, "affine")):
                rank.side_effect = [{"paths": ["trim"]}, [["bad"], ["good"]]]
                check.side_effect = [dict(old, score=99.57, points=375, paths=["trim"]),
                                     None, dict(old, score=final, paths=["good"])]
                propose.return_value = [["good"]]
                result = fit.refine_scale(None, old, 2171, 100, 99.8, .0018,
                                          wide=mode == "wide", affine=mode == "affine")
                self.assertEqual(result["score"], max(old["score"], final))
                self.assertEqual(rank.call_args.args[1]["paths"], ["trim"])
                self.assertEqual(rank.call_args.args[1]["scaleSeeds"], mode)
                self.assertEqual(result["paths"], ["good"] if final > old["score"] else old["paths"])

    def test_preserve_snapshot_and_existing_candidate(self):
        rows = {"半": dict(char="半", score=99.73, paths=[], speed=570),
                "一": dict(char="一", score=99.80, paths=[], speed=570)}
        with tempfile.TemporaryDirectory() as folder, patch.object(fit, "load", return_value=rows):
            root = Path(folder)
            with patch.object(fit, "WINDOWS_CATALOG", root/"live"):
                fit.WINDOWS_CATALOG.write_text("original")
                fit.prepare(root, 99.8)
                self.assertFalse((root/"一.json").exists())
                dest = root/"半.json"
                saved = json.loads(dest.read_text(encoding="utf8"))
                self.assertEqual(saved["input"], route_id(rows["半"]))
                saved["row"]["score"] = 99.81
                dest.write_text(json.dumps(saved))
                fit.WINDOWS_CATALOG.write_text("updated")
                fit.prepare(root, 99.8)
                self.assertEqual((root/"base.jsonl").read_text(), "original")
                self.assertEqual(json.loads(dest.read_text()), saved)


@unittest.skipUnless(os.getenv("BIMOJI_LAYOUT") and os.getenv("BIMOJI_CUSTOM"),
                     "requires the compiled layout library and local Windows references")
class LayoutTest(unittest.TestCase):
    def test_fine_brush(self):
        fit.init(Path(os.environ["BIMOJI_LAYOUT"]), Path(os.environ["BIMOJI_CUSTOM"]), True)
        self.addCleanup(fit.j.pw.stop)
        self.addCleanup(fit.j.browser.close)
        self.addCleanup(setattr, fit, "fine_fit", None)
        coarse = fit.brush_atlas(fit.j.render, 32)
        self.assertEqual(fit.stamps.shape, (128, 128, 10, 10))
        self.assertTrue(fit.stamps.flags.c_contiguous)
        self.assertTrue(fit.np.array_equal(coarse, fit.stamps[::4, ::4]))
        self.assertFalse(fit.np.array_equal(coarse, fit.stamps[1::4, 1::4]))
        row = load(WINDOWS_CATALOG)["今"]
        handle = fit.j.bind(fit.j.render, "今", fit.j.models["今"])
        self.addCleanup(handle.dispose)
        for mode in ({}, dict(center=True), dict(project=True, cell=True, mixed=True)):
            proposals = fit.propose(handle, row, 312797, 450, .0018, True, **mode)
            self.assertEqual(len(proposals), 4)
            for lines in proposals:
                self.assertEqual(list(map(len, lines)), list(map(len, row["paths"])))
        proposal, = fit.propose(handle, row, 312797, 450, .0001, False, skeleton=True)
        self.assertEqual(list(map(len, proposal)), list(map(len, row["paths"])))
        self.assertIsNotNone(fit.check(handle, "今", proposal))
        with self.assertRaises(ValueError):
            fit.propose(handle, row, 312797, 450, .0001, True, skeleton=True)
        with patch.object(fit, "stamps", coarse), self.assertRaises(ValueError):
            fit.propose(handle, row, 312797, 100, .0018, False)

    def test_normal_brush_resume(self):
        fit.init(Path(os.environ["BIMOJI_LAYOUT"]), Path(os.environ["BIMOJI_CUSTOM"]),
                 normal_brush=True)
        self.addCleanup(fit.j.pw.stop)
        self.addCleanup(fit.j.browser.close)
        self.addCleanup(setattr, fit, "fine_fit", None)
        self.assertEqual(fit.stamps.shape, (128, 128, 10, 10))
        row = load(WINDOWS_CATALOG)["百"]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"百.json"
            prior = "layout-v2-754421-500-99.95-0-True-fine-brush"
            path.write_text(json.dumps(dict(input=route_id(row), before=row["score"],
                                            row=row, stages=[prior])), encoding="utf8")
            task = (path, 754421, 500, 99.95, 0, True)
            _, before, after = fit.improve(task)
            self.assertGreaterEqual(after, before)
            saved = path.read_bytes()
            if before < 99.95:
                self.assertEqual(json.loads(saved)["stages"], [prior, prior.replace("fine", "normal")])
            self.assertEqual(fit.improve(task), ("百", after, after))
            self.assertEqual(path.read_bytes(), saved)

    def test_candidate_transport(self):
        fit.init(Path(os.environ["BIMOJI_LAYOUT"]), Path(os.environ["BIMOJI_CUSTOM"]))
        self.addCleanup(fit.j.pw.stop)
        self.addCleanup(fit.j.browser.close)
        rows = load(WINDOWS_CATALOG)
        for char in "口美氏飲":
            handle = fit.j.bind(fit.j.render, char, fit.j.models[char])
            try:
                row = rows[char]
                data = fit.samples(row["paths"], fit.DUEL_SPEED, char=char)
                expected_path = handle.evaluate("""(render, data) => {
                    for (const line of data.strokes) for (const p of line) p.width=.029;
                    const z=render({...data, pathOnly:true}).path;
                    z.pixels=btoa(String.fromCharCode(...z.pixels));
                    return z;
                }""", data)
                self.assertEqual(fit.render_path(handle, data), expected_path)
                choices = fit.propose(handle, row, 317021, 650, .0018, True)
                params = dict(char=char, paths=row["paths"], speed=fit.DUEL_SPEED,
                              variant=317021, cells=True, timed=True, budget=True,
                              pointLimit=500, strokeLimit=80, reuseCanvas=True, limit=9,
                              plateau=True, goal=.99805, suggestions=choices)
                expected = handle.evaluate(fit.j.SEARCH, params)
                self.assertEqual(fit.rank_candidates(handle, params), expected)
                if char == "口":
                    split = dict(params, suggestions=None, splitStrokes=True, strokeLimit=row["lines"])
                    self.assertEqual(fit.rank_candidates(handle, split), row["paths"])
                    split["splitStrokes"] = "overlap"
                    self.assertEqual(fit.rank_candidates(handle, split), row["paths"])
                    split["strokeLimit"] = min(80, row["lines"] + 2)
                    lines = fit.rank_candidates(handle, split)
                    self.assertLessEqual(len(lines), split["strokeLimit"])
                    self.assertIsNotNone(fit.check(handle, char, lines))
                if char in "美口飲":
                    params.pop("suggestions")
                    params["scaleSeeds"] = {"口": "wide", "美": True, "飲": "affine"}[char]
                    if char == "飲":
                        params["variant"] = 984173
                    seeds = fit.rank_candidates(handle, params)
                    self.assertIn(len(seeds), (1, 2, 3) if char == "口" else (1, 2))
                    for lines in seeds:
                        self.assertEqual(len(lines), row["lines"])
                        self.assertIsNotNone(fit.check(handle, char, lines))
            finally:
                handle.dispose()

    def test_verified_and_resumable(self):
        fit.init(Path(os.environ["BIMOJI_LAYOUT"]), Path(os.environ["BIMOJI_CUSTOM"]))
        self.addCleanup(fit.j.pw.stop)
        self.addCleanup(fit.j.browser.close)
        rows = load(WINDOWS_CATALOG)
        with tempfile.TemporaryDirectory() as folder:
            for char in "氏候報貧村協朝":
                row = rows[char]
                path = Path(folder)/f"{char}.json"
                path.write_text(json.dumps(dict(input=route_id(row), before=row["score"],
                                                row=row, stages=[])), encoding="utf8")
                task = (path, 716000, 500, 99.95, 0, char in "候村", char == "報",
                        char == "貧", None, char == "村", char == "協", char == "朝")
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
