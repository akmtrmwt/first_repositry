import unittest

from site_catalog import WINDOWS_CATALOG, load, route_id
from staged_fit import PARTS, beam, boxes, graft


class StagedFitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = load(WINDOWS_CATALOG)

    def test_integer_boxes(self):
        self.assertEqual(boxes({"bounds": [176,111]}, [182,115])[0], (176,111))
        self.assertEqual(boxes({"bounds": [137,159]}, [157,182])[0], (162,188))

    def test_beam_keeps_distinct_ties(self):
        r = self.rows["山"]
        a = dict(self.rows["皿"], score=r["score"])
        b = dict(self.rows["丁"], score=r["score"])
        beam_rows = beam([r,a,b,r,dict(self.rows["手"],score=90)])
        self.assertEqual({route_id(x) for x in beam_rows}, {route_id(x) for x in [a,b,r]})

    def test_transfer_changes_only_selected_paths(self):
        for c, (_, _, target) in PARTS.items():
            row = self.rows[c]
            original = route_id(row)
            trials = list(graft(row, self.rows))
            self.assertEqual(len(trials), 4)
            for paths in trials:
                self.assertEqual({i for i,(p,q) in enumerate(zip(row["paths"], paths))
                                  if p != q}, set(target))
                self.assertTrue(all(0 < x < 100 and 0 < y < 100 for l in paths for x,y in l))
            self.assertEqual(original,route_id(row))
