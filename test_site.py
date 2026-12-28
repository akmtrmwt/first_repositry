import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

import numpy as np
from playwright.sync_api import sync_playwright

from draw import trajectory
from local_score import mouse_widths, renderer, replay
from site_catalog import CHARS, TIMED_WIDTH, check_font, load, validate
from site_routes import build, estimate, trace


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
            self.assertGreater(row["score"], 0, char)

    def test_site_lookup(self):
        with self.assertRaises(ValueError):
            trajectory("鬱", 1, 0, 0, profile="site")
        paths = trajectory("字", 1, 0, 0, profile="site")
        self.assertEqual(len(paths), load()["字"]["lines"])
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
            build(renderer(browser, font), "字一", output)
            browser.close()
            saved = load()
            for row in map(json.loads, output.read_text().splitlines()):
                self.assertEqual(row, saved[row["char"]])
