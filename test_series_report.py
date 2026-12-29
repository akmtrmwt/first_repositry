import unittest
from series_report import scoreboard


class Reporting(unittest.TestCase):
    def test_opponent_and_delta(self):
        chars = "討在羽保美"
        report = dict(result="勝ち！", total="5字合計 自分 497.45 対 相手 496.00",
                      rounds=[dict(index=i, char=c, predicted=99.50)
                              for i,c in enumerate(chars,1)],
                      scores=[f"{i}字目「{c}」 自分 99.49点、相手 99.20点"
                              for i,c in enumerate(chars,1)])
        result = scoreboard(report)
        self.assertIn("討 99.50 99.49 -0.01 99.20", result)
        self.assertIn("合計 497.50 497.45 -0.05 496.00", result)
        self.assertTrue(result.endswith("勝ち！"))
        report["rounds"][0]["char"] = "木"
        self.assertIn("討 — 99.49 — 99.20", scoreboard(report))
        self.assertIn("合計 — 497.45 — 496.00", scoreboard(report))
