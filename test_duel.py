import json
import shutil
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from playwright.sync_api import sync_playwright
from audit_duel import match_summary
from duel import play, current, main


class DuelTest(unittest.TestCase):
    def test_series_refreshes_routes_between_matches(self):
        with TemporaryDirectory() as folder:
            catalog = Path(folder)/"routes.jsonl"

            def write_route(x):
                row = dict(char="木", paths=[[[x, 20], [50, 50]]], speed=570,
                           seconds=1, lines=1, score=99)
                catalog.write_text(json.dumps(row), encoding="utf8")

            def series(page, rows, *args, before_match, adaptive):
                self.assertIsNone(adaptive)
                before_match(page)
                first = rows["木"]
                write_route(30)
                self.assertIs(rows["木"], first)
                before_match(page)
                self.assertEqual(rows["木"]["paths"][0][0], [30, 20])
                catalog.write_text("{", encoding="utf8")
                before_match(page)
                self.assertEqual(rows["木"]["paths"][0][0], [30, 20])
                write_route(40)
                before_match(page)
                self.assertEqual(rows["木"]["paths"][0][0], [40, 20])

            write_route(20)
            with patch("sys.argv", ["duel.py", "--series", "--catalog", str(catalog)]), \
                    patch("site_catalog.CHARS", "木"), patch("duel.data_dir", return_value=Path(folder)), \
                    patch("duel.open_profile"), \
                    patch("duel.run_series", side_effect=series) as run:
                main()
                run.assert_called_once()

    def test_summary_excludes_incomplete_and_reports_cancelling_errors(self):
        report = dict(rounds=[
            dict(index=1, char="浅", predicted=96.61, status="clicked"),
            dict(index=2, char="西", predicted=97.74, status="clicked"),
            dict(index=3, char="肥", predicted=97.90, status="auto")],
            scores=["1字目「浅」 自分 96.59点", "2字目「西」 自分 97.76点",
                    "3字目「肥」 自分 0.00点"])
        summary = match_summary(report)
        self.assertIn("浅 96.61 96.59 -0.02", summary)
        self.assertIn("西 97.74 97.76 +0.02", summary)
        self.assertNotIn("肥", summary)
        self.assertIn("194.35 194.35 +0.00", summary)
        self.assertIn("0/2字、最大絶対誤差 0.02点", summary)
        self.assertIn("除外", summary)

    def test_target_summary_keeps_timeout_and_exact_boundary(self):
        report = dict(target=75, rounds=[
            dict(index=1, char="木", predicted=76.99, status="clicked"),
            dict(index=2, char="口", predicted=72.99, status="clicked"),
            dict(index=3, char="日", status="late")],
            scores=["1字目「木」 自分 77点", "2字目「口」 自分 72.99点",
                    "3字目「日」 自分 0.00点"])
        summary = match_summary(report)
        self.assertIn("木 75.00 77.00 +2.00", summary)
        self.assertIn("口 75.00 72.99 -2.01", summary)
        self.assertIn("日 75.00 0.00 -75.00", summary)
        self.assertIn("目標±2点以内 1/3字、最大絶対差 75.00点", summary)
        self.assertIn("誤差0.01点以内 2/2字", summary)

    def test_five(self):
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
            page = browser.new_page(offline=True)
            page.set_content("""
            <div class="brush-clock"><b role="timer">開始まで 1 秒</b></div>
            <div class="brush-tiles"></div>
            <div class="brush-sheet" data-closed="false"><canvas width="344" height="344"></canvas></div>
            <button disabled></button>
            <script>
            const words = [...'一十木田議'], button=document.querySelector('button');
            let i=0;
            function show(){
              document.querySelector('.brush-tiles').innerHTML=words.map((x,j)=>
                '<b aria-current="'+(i===j)+'">'+x+'<small>―</small></b>').join('');
              button.textContent='「'+words[i]+'」を確定';
              button.disabled=true;
            }
            show();
            document.querySelector('canvas').onpointerup=()=>button.disabled=false;
            button.onclick=()=>{
              if (++i<5) show();
              else document.body.innerHTML='<div class="brush-verdict"><h2>完了</h2></div><p class="brush-final-score">5字</p>';
            };
            </script>""")
            self.assertIsNone(current(page))
            page.locator('[role=timer]').evaluate("e=>e.textContent='残り 15 秒'")
            rows = {c:dict(paths=[[[40, 50], [60, 50]]], seconds=.3, speed=285, score=95.12) for c in "一十木田議"}
            report = dict(rounds=[])
            self.assertTrue(play(page, rows, report, timeout=12))
            self.assertEqual("".join(r["char"] for r in report["rounds"]), "一十木田議")
            self.assertTrue(all(r["route_id"] for r in report["rounds"]))
            self.assertTrue(all(r["predicted"] == 95.12 for r in report["rounds"]))
            for entry in report["rounds"]:
                self.assertEqual(entry["estimated"], .3)
                self.assertGreaterEqual(entry["elapsed"], entry["seconds"])
                self.assertIn("left_after_draw", entry)
            self.assertEqual(report["result"], "完了")
            browser.close()
