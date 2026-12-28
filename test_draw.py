import unittest
import shutil
from playwright.sync_api import sync_playwright

from draw import LOCAL, draw, trajectory


class DrawingTest(unittest.TestCase):
    def test_transform(self):
        self.assertEqual(trajectory("一", 0.5, 2, -3), [[(.335, .48), (.705, .46)]])
        for scale in [0, -1, 2, float("nan")]:
            with self.assertRaises(ValueError):
                trajectory("日", scale, 0, 0)

    def test_browser(self):
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
            page = browser.new_page()
            page.set_content(LOCAL.read_text(encoding="utf-8"))
            paper = page.locator("canvas")
            for n, char in enumerate("一十三日", 1):
                with self.subTest(char=char):
                    page.set_viewport_size({"width": 300 + 100*n, "height": 600})
                    draw(page, paper, trajectory(char, 1, 0, 0), 20)
                    self.assertEqual(page.locator("output").inner_text(), str(n))
                    x, y = [(13, 52), (50, 80), (50, 49), (75, 30)][n-1]
                    pixel = "(c, p) => c.getContext('2d').getImageData(...p, 1, 1).data[3]"
                    self.assertEqual(paper.evaluate(pixel, [x*9, y*9]), 255)
                    page.get_by_role("button").click()
                    self.assertEqual(paper.evaluate(pixel, [x*9, y*9]), 0)
            browser.close()

    def test_sweep(self):
        base = trajectory("木", 1, 0, 0)
        adjusted = trajectory("木", 1, 0, 0, 4)
        self.assertEqual(base[:3], adjusted[:3])
        self.assertEqual(base[-1][0], adjusted[-1][0])
        self.assertEqual(adjusted[-1][-1], (.84, .72))
        with self.assertRaises(ValueError):
            trajectory("日", 1, 0, 0, 4)

    def test_metrics(self):
        from experiment import metrics
        text = """今日の1位 99.95点
        84.27
        点
        評価 A 字の大きさ お手本の103% 中心のずれ 用紙の幅の1%
        お手本再現 87% はみ出し少 94% インク量比 85%"""
        self.assertEqual(metrics(text), dict(score=84.27, size=103, offset=1,
                                             recall=87, precision=94, ink=85))
        with self.assertRaises(ValueError):
            metrics(text[:-1])

    def test_offline_guards(self):
        from experiment import CASES, trial
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
            page = browser.new_page()
            page.set_content("<p>「日」 にち ★ 現在 0画</p><canvas></canvas>")
            with self.assertRaisesRegex(RuntimeError, "オフライン"):
                trial(page, None, "base", CASES["base"])
            page.context.set_offline(True)
            with self.assertRaisesRegex(RuntimeError, "お題"):
                trial(page, None, "base", CASES["base"])
            browser.close()
