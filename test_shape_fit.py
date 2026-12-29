import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

from shape_fit import fit, roughness


class ShapeFitTests(unittest.TestCase):
    def test_roughness(self):
        self.assertEqual(roughness([[[1, 1], [2, 1], [4, 1]]]), 0)
        self.assertGreater(roughness([[[1, 1], [2, 2], [4, 1]]]), 0)

    def test_smooth_tie_and_reject_regression(self):
        a = [[[1, 1], [2, 3], [3, 1]]]
        b = [[[1, 1], [2, 2], [3, 1]]]
        c = [[[1, 1], [2, 1], [3, 1]]]
        base = dict(char="利", speed=570, score=99.15, paths=a)
        h = Mock()
        h.evaluate.side_effect = [b, c, a, c]
        trials = [dict(base, paths=paths, score=value) for paths, value in
                  [(b, 99.15), (c, 99.14), (a, 99.15), (c, 99.30)]]
        pixels = np.zeros((128, 128))
        pixels[50, 20:90] = 255
        with tempfile.TemporaryDirectory() as tmp, patch("shape_fit.check", side_effect=trials):
            args = SimpleNamespace(mixed=False, passes=1, rounds=100, seed=52000, out=Path(tmp))
            fit(h, base, {"pixels": pixels}, args)
            data = json.loads((args.out/"利.json").read_text(encoding="utf8"))
            self.assertEqual(data["row"], trials[-1])
            for call in h.evaluate.call_args_list[1:]:
                self.assertEqual(call.args[1]["paths"], b)
