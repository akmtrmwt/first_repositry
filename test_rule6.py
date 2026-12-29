"""Regression checks for rule 6 using the five timed Windows observations."""
import csv
import math
import os
from pathlib import Path
import shutil
import unittest

from playwright.sync_api import sync_playwright

from local_score import renderer
from optimize_site import SEARCH
from site_catalog import ROOT, WINDOWS_CATALOG, load, route_id
from site_routes import measure
from windows_routes import bind, read_refs


class Rule6Tests(unittest.TestCase):
    def test_rule6_snapshot(self):
        with (ROOT/"docs/windows-rules6.csv").open(encoding="utf-8-sig") as f:
            rows = {row["char"]: row for row in csv.DictReader(f)}
        self.assertEqual(set(rows), set(load(WINDOWS_CATALOG)))
        for char, row in rows.items():
            self.assertEqual(float(row["rule6"]), float(row["official"]), char)
            self.assertLessEqual(abs(float(row["proxy"])-float(row["official"])), .010001, char)
        self.assertEqual([float(rows[c]["rule6"]) for c in "央貴柿住裏"],
                         [98.21, 99.01, 97.01, 98.79, 99.70])

    @unittest.skipUnless(os.getenv("BIMOJI_FONT") and os.getenv("BIMOJI_REFS"),
                         "requires site font and Windows references")
    def test_live_catalog_against_both_scorers(self):
        rows = load(WINDOWS_CATALOG)
        refs, _ = read_refs(Path(os.environ["BIMOJI_REFS"]))
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
            handle = renderer(browser, Path(os.environ["BIMOJI_FONT"]))
            for c in "央貴柿住裏":
                r = rows[c]
                h = bind(handle, c, refs[c])
                with self.subTest(char=c, route=route_id(r)):
                    actual = measure(h, c, r["paths"], speed=r["speed"], limit=9)
                    self.assertEqual(r["score"], actual["score"])
                    proxy = h.evaluate(SEARCH, dict(char=c, paths=r["paths"], speed=r["speed"],
                        variant=99, cells=True, plateau=True, timed=True, inspect=True))
                    self.assertLessEqual(abs(math.floor(proxy*100)/100-r["score"]), .010001)
                h.dispose()
            browser.close()
