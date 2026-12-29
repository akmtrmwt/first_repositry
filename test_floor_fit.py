import csv
import unittest

from site_catalog import WINDOWS_CATALOG, ROOT, load, route_id


class WindowsRoutesTest(unittest.TestCase):
    def test_catalog_scores(self):
        rows = load(WINDOWS_CATALOG)
        with (ROOT/"docs/windows-scores.csv").open(encoding="utf-8-sig") as f:
            sheet = list(csv.DictReader(f))
        self.assertEqual(list(rows), [x["char"] for x in sheet])
        for x in sheet:
            c = x["char"]
            r = rows[c]
            self.assertEqual(float(x["after"]), r["score"], c)
            self.assertEqual(float(x["seconds"]), r["seconds"], c)
            self.assertEqual(x["route_id"], route_id(r), c)

    def test_low_cohort(self):
        with (ROOT/"docs/windows-floor.csv").open(encoding="utf-8-sig") as f:
            cohort = list(csv.DictReader(f))
        self.assertEqual(len({x["char"] for x in cohort}), 21)
        for x in cohort:
            self.assertLess(float(x["before"]), 99)
            self.assertGreaterEqual(float(x["after"]), 99)
            self.assertLessEqual(float(x["seconds"]), 9)
            self.assertLessEqual(int(x["points"]), 500)
