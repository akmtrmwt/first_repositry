import shutil
import unittest
from playwright.sync_api import sync_playwright
from duel import play, current


class DuelTest(unittest.TestCase):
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
            self.assertEqual(report["result"], "完了")
            browser.close()
