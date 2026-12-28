import unittest
from unittest.mock import patch

from diagnose_asai import baseline, compare_images, metrics, planned, retime


class AsaiTests(unittest.TestCase):
    def test_reference(self):
        fixture = baseline()
        self.assertEqual(fixture["row"]["score"], 96.61)
        self.assertEqual(sum(map(len, fixture["strokes"])), 192)
        self.assertEqual(fixture["strokes"], planned(fixture["row"]))
        result = metrics(fixture["images"])
        self.assertEqual(result["score"], 96.61)
        self.assertEqual(result["report"]["split_loss"], 0)
        ceiling = result["report"]["perfect_geometry"]
        self.assertGreaterEqual(ceiling, result["score"])
        self.assertLessEqual(ceiling, 99.95)

    def test_retime_keeps_coordinates_and_does_not_guess_missing_points(self):
        recorded = [[dict(x=.25, y=.33, t=56)]]
        self.assertEqual(retime([[dict(t=7)]], recorded), [[dict(x=.25, y=.33, t=7)]])
        self.assertEqual(recorded[0][0]["t"], 56)
        self.assertIsNone(retime([[]], recorded))

    def test_one_swap_per_score(self):
        keys = ("ref", "path", "ink", "wobble")
        with patch("diagnose_asai.score", return_value={"score": 75}) as calc:
            compare_images(dict.fromkeys(keys, 0), dict.fromkeys(keys, 1))
            self.assertEqual(len(calc.call_args_list), len(keys))
            for key, call in zip(keys, calc.call_args_list):
                self.assertEqual(call.args[0], {k: int(k == key) for k in keys})
