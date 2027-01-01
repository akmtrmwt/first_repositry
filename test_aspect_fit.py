import unittest
from unittest.mock import Mock, patch

import aspect_fit as fit


class AspectFitTest(unittest.TestCase):
    def test_aspect_rounding(self):
        self.assertEqual(fit.target_bounds([178, 173], [180, 176]), [178, 174])
        self.assertEqual(fit.target_bounds([173, 177], [173, 176]), [174, 177])
        self.assertEqual(fit.target_bounds([150, 172], [100, 100]), [172, 172])

    def test_size_penalty_limits_perfect_centerline(self):
        for side, cap in [(167, 99.82), (168, 99.89), (179, 99.95), (191, 99.85)]:
            self.assertEqual(fit.placement_ceiling([side, side], [100, 100]), cap)

    def test_nearest_reachable_crop(self):
        ref = [100, 100]
        self.assertEqual(fit.reachable_bounds([168, 168], ref, 99.90), [169, 169])
        self.assertEqual(fit.reachable_bounds([168, 168], ref, 99.95), [170, 170])
        self.assertEqual(fit.reachable_bounds([168, 168], ref, 99.89), [168, 168])
        self.assertEqual(fit.reachable_bounds([191, 191], ref, 99.90), [190, 190])

    def test_closer_crops_keep_score_ceiling(self):
        ref = [162, 172]
        choices = fit.closer_bounds([170, 181], ref, 99.95)
        self.assertEqual(choices, [[175, 186], [165, 175], [176, 187]])
        self.assertTrue(all(fit.placement_ceiling(b, ref) >= 99.95 for b in choices))
        self.assertEqual(fit.closer_bounds(ref, ref, 99.95), [])

    @patch("aspect_fit.check")
    def test_stroke_scaling_keeps_best_verified_trial(self, check):
        winner = dict(self.row, score=99.95)
        check.side_effect = [dict(self.row, score=99.91), winner]
        self.assertIs(fit.refine(self.handle, self.row, self.ref, goal=99.95,
                                 scale_strokes=True), winner)
        first, second = [call.args[1] for call in self.handle.evaluate.call_args_list]
        self.assertTrue(first["scaleStrokes"])
        self.assertEqual(second["paths"], ["first"])
        self.assertEqual((second["pointLimit"], second["strokeLimit"], second["limit"]), (500, 80, 9))

    @patch("aspect_fit.check", return_value=None)
    def test_stroke_scaling_rejects_invalid_routes(self, check):
        self.handle.evaluate.side_effect = [None, dict(remaining=0, lines=["bad"]), None, None, None, None]
        self.assertIs(fit.refine(self.handle, self.row, self.ref, goal=99.95,
                                 scale_strokes=True), self.row)
        check.assert_called_once_with(self.handle, "今", ["bad"])
        initial, retry = [call.args[1] for call in self.handle.evaluate.call_args_list[:2]]
        self.assertNotIn("correctScale", initial)
        self.assertEqual(retry, dict(initial, correctScale=True))

    @patch("aspect_fit.check")
    def test_ink_polish_can_require_a_second_crossing_repair(self, check):
        self.handle.evaluate.side_effect = [dict(lines=[i]) for i in (1, 2, 3)]
        winner = dict(self.row, score=99.95)
        check.side_effect = [dict(self.row, score=s) for s in (98.91, 99.71, 99.57)] + [winner]
        result = fit.finish_skeleton(self.handle, self.row, dict(lines=[0], remaining=0),
                                     dict(char="今"), 99.95, 1100)
        self.assertIs(result, winner)
        params = [call.args[1] for call in self.handle.evaluate.call_args_list]
        self.assertEqual([p["paths"] for p in params], [[0], [1], [2]])
        self.assertTrue(params[0]["repairCrossings"])
        self.assertTrue(params[1]["matchInk"])
        self.assertTrue(params[2]["repairCrossings"])

    @patch("aspect_fit.check")
    def test_ink_polish_keeps_prior_gain_when_replay_fails(self, check):
        self.handle.evaluate.side_effect = [None, dict(lines=["bad"])]
        improved = dict(self.row, score=99.90)
        check.side_effect = [improved, None]
        result = fit.finish_skeleton(self.handle, self.row, dict(lines=[0], remaining=0),
                                     dict(char="今"), 99.95, 1100)
        self.assertIs(result, improved)

    def setUp(self):
        self.row = dict(char="今", score=99.75, lines=11, points=263, paths=[[[5, 5], [25, 25]]])
        self.ref = dict(bounds=[180, 176])
        self.handle = Mock()
        self.handle.evaluate.side_effect = [
            dict(start=116, remaining=4, lines=["first"]),
            dict(start=4, remaining=0, lines=["second"]),
            None,
        ]
        for func, value in (("render_path", {"bounds": [178, 173]}), ("refine_projection", self.row)):
            stub = patch.object(fit.fit, func, return_value=value)
            stub.start()
            self.addCleanup(stub.stop)

    @patch("aspect_fit.check")
    def test_second_pass_uses_raw_candidate_and_full_score(self, check):
        winner = dict(self.row, score=99.95)
        check.return_value = winner
        self.assertIs(fit.refine(self.handle, self.row, self.ref), winner)
        first, second = [call.args[1] for call in self.handle.evaluate.call_args_list]
        self.assertEqual(first["bounds"], [178, 174])
        self.assertEqual(second["paths"], ["first"])
        self.assertEqual((second["pointLimit"], second["strokeLimit"], second["limit"]), (500, 80, 9))
        check.assert_called_once_with(self.handle, "今", ["second"])

    @patch("aspect_fit.check")
    def test_reject_invalid_or_lower_score_despite_exact_centerline(self, check):
        check.side_effect = [dict(self.row, score=98.15), None]
        self.assertIs(fit.refine(self.handle, self.row, self.ref), self.row)
        self.assertEqual(check.call_count, 2)

    @patch("aspect_fit.check")
    def test_repair_is_verified_when_centerline_already_matches(self, check):
        self.handle.evaluate.side_effect = [
            dict(start=117, remaining=0, lines=["exact"]),
            dict(start=.138, ratio=.117, lines=["fixed"]),
        ]
        winner = dict(self.row, score=99.95)
        check.side_effect = [dict(self.row, score=98.15), winner]
        self.assertIs(fit.refine(self.handle, self.row, self.ref), winner)
        check.assert_called_with(self.handle, "今", ["fixed"])
        self.assertTrue(self.handle.evaluate.call_args.args[1]["repairCrossings"])

    def test_rebalance_retries_distinct_lower_scoring_routes(self):
        first = dict(self.row, paths=["a"], score=99.72)
        second = dict(self.row, paths=["b"], score=99.66)
        low = dict(self.row, paths=["c"], score=99.54)
        winner = dict(second, score=99.92)
        fit.fit.refine_projection.side_effect = [first, winner]
        self.assertIs(fit.rebalance(self.handle, self.row, [low, second, first, first],
                                    99.95, 123), winner)
        calls = fit.fit.refine_projection.call_args_list
        self.assertEqual([c.args[1] for c in calls], [first, second])
        self.assertTrue(all(c.kwargs["passes"] == 5 for c in calls))

    def test_rebalance_preserves_verified_gain_and_stops_at_goal(self):
        improved = dict(self.row, score=99.83)
        self.assertIs(fit.rebalance(self.handle, self.row, [improved], 99.90, 123), improved)
        fit.fit.refine_projection.reset_mock()
        self.assertIs(fit.rebalance(self.handle, self.row, [improved], 99.80, 123), improved)
        fit.fit.refine_projection.assert_not_called()

    @patch("aspect_fit.check")
    def test_multi_start_only_uses_validated_candidates(self, check):
        self.handle.evaluate.side_effect = [dict(start=4, remaining=1, lines=["bad"])]
        check.return_value = None
        self.assertIs(fit.refine(self.handle, self.row, self.ref, polish=0,
                                 multi_start=True), self.row)
        fit.fit.refine_projection.assert_not_called()

    @patch("aspect_fit.check")
    def test_outline_holds_size_and_only_keeps_verified_improvements(self, check):
        check.side_effect = [dict(self.row, score=99.60), None]
        result = fit.refine(self.handle, self.row, self.ref, goal=99.95,
                            rounds=1750, polish=1800, local_outline=True)
        self.assertIs(result, self.row)
        first, second = [call.args[1] for call in self.handle.evaluate.call_args_list]
        self.assertFalse(first["localOutline"])
        self.assertTrue(second["localOutline"])
        self.assertEqual(second["paths"], ["first"])
        self.assertEqual([first["rounds"], second["rounds"]], [1750, 1800])
        for params in (first, second):
            self.assertEqual(params["bounds"], [178, 173])
            self.assertEqual((params["pointLimit"], params["strokeLimit"], params["limit"]),
                             (500, 80, 9))

    @patch("aspect_fit.thin")
    @patch("aspect_fit.skeleton_distance")
    @patch("aspect_fit.fit.propose")
    @patch("aspect_fit.check")
    def test_restarts_keep_closest_separate_from_winner(self, check, propose, distance, thin):
        ref = dict(pixels=[0] * 16384)
        bounds = [178, 173]
        distance.side_effect = [(8, bounds), (1, bounds), (4, bounds), (0, bounds)]
        closest = dict(self.row, score=99.20)
        winner = dict(self.row, score=99.91)
        check.side_effect = [closest, winner, dict(self.row, score=99.95)]
        propose.return_value = [self.row["paths"]]
        result = fit.restart_skeleton(self.handle, self.row, ref, 99.95, 100, 0, 123)
        self.assertEqual(result["score"], 99.95)
        calls = propose.call_args_list
        self.assertEqual(len(calls), 3)
        self.assertIs(calls[0].args[1], self.row)
        self.assertIs(calls[1].args[1], self.row)
        self.assertIs(calls[2].args[1], closest)
        self.assertEqual(len({call.args[2] for call in calls}), 3)
        self.assertTrue(all(call.kwargs["skeleton"] for call in calls))

    @patch("aspect_fit.thin")
    @patch("aspect_fit.skeleton_distance")
    @patch("aspect_fit.fit.propose")
    @patch("aspect_fit.check")
    def test_restarts_reject_invalid_and_changed_crop(self, check, propose, distance, thin):
        ref = dict(pixels=[0] * 16384)
        distance.side_effect = [(1, [170, 169]), (0, [171, 169])]
        propose.return_value = [self.row["paths"]]
        check.side_effect = [None, dict(self.row, score=99.95)]
        result = fit.restart_skeleton(self.handle, self.row, ref, 99.95, 100, 10, 123, attempts=2)
        self.assertIs(result, self.row)
        self.handle.evaluate.assert_not_called()

    @patch("aspect_fit.skeleton_distance")
    @patch("aspect_fit.fit.propose")
    @patch("aspect_fit.check")
    def test_transfer_keeps_real_score_and_crop(self, check, propose, distance):
        mask = bytearray(128*128)
        mask[50*128+40] = 255
        fit.fit.render_path.return_value = {"pixels": fit.base64.b64encode(mask)}
        bounds = [166, 181]
        distance.side_effect = [(2, bounds), (0, [165, 181]), (0, bounds)]
        winner = dict(self.row, score=99.94)
        check.side_effect = [winner, dict(self.row, score=99.95), dict(self.row, score=99.72)]
        propose.return_value = [self.row["paths"]]
        result = fit.transfer_centerline(self.handle, self.row, bounds, 99.95, 100, 0, 123)
        self.assertIs(result, winner)
        self.assertEqual(propose.call_count, 2)
        opts = self.handle.evaluate.call_args.args[1]
        self.assertEqual(opts["guidePixels"], [50*128+40])
        self.assertEqual((opts["pointLimit"], opts["strokeLimit"], opts["limit"]), (500, 80, 9))
        self.assertEqual(propose.call_args.kwargs["guide_pixels"].tobytes(), mask)

    @patch("aspect_fit.skeleton_distance", return_value=(0, [179, 168]))
    @patch("aspect_fit.check")
    def test_transfer_polishes_exact_guide_and_retries_low_score(self, check, distance):
        mask = bytearray(128*128)
        mask[50*128+96] = 255
        fit.fit.render_path.return_value = {"pixels": fit.base64.b64encode(mask)}
        self.handle.evaluate.side_effect = [
            dict(lines=["a"]), None, None, dict(lines=["b"]), None, dict(lines=["ink"])]
        winner = dict(self.row, score=99.95)
        check.side_effect = [self.row, self.row, self.row, self.row, winner]
        result = fit.transfer_centerline(self.handle, self.row, [179, 168], 99.95, 100, 80, 123)
        self.assertIs(result, winner)
        options = [call.args[1] for call in self.handle.evaluate.call_args_list]
        self.assertTrue(all(opt["guidePixels"] == [50*128+96] for opt in options))
        self.assertTrue(options[1]["repairCrossings"])
        self.assertTrue(options[2]["matchInk"])
        self.assertNotEqual(options[0]["variant"], options[3]["variant"])
        self.assertEqual(check.call_args.args[-1], ["ink"])

    @patch("aspect_fit.check", return_value=None)
    def test_transfer_rejects_invalid_routes(self, check):
        fit.fit.render_path.return_value = {"pixels": fit.base64.b64encode(bytes(128*128))}
        self.handle.evaluate.side_effect = None
        self.handle.evaluate.return_value = dict(lines=["invalid"])
        self.assertIs(fit.transfer_centerline(self.handle, self.row, [166, 181],
                                             99.95, 100, 0, 123), self.row)
        self.assertEqual(check.call_count, 5)

    def test_stop_at_goal(self):
        self.assertIs(fit.refine(self.handle, self.row, self.ref, goal=99.75), self.row)
        self.handle.evaluate.assert_not_called()


if __name__ == "__main__":
    unittest.main()
