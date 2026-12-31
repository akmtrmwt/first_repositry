import shutil
import csv
import signal
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import sync_playwright

from duel import SITE, run_series, session
from duel_history import summary


LOBBY = """<!doctype html><meta charset="utf-8">
<button onclick="location.hash='duel'">全国対戦</button>
<label><input type="checkbox" checked>月間レート戦に参加</label>
<button onclick="finish()">対戦相手を探す</button>
<script>
function finish() {
    const games = Number(localStorage.games || 0) + 1;
    localStorage.games = games;
    document.body.innerHTML = '<div class="brush-verdict"><h2>勝ち！</h2></div>'+
        '<p class="brush-final-score">自分 410.00 対 相手 400.00</p>'+
        '<strong>レート 1500 → 1512</strong>'+
        '<input aria-label="月間ランキング名"><button>月間ランキング名を保存</button>';
    document.querySelector('button').onclick = () => {
        localStorage.nickname = document.querySelector('input').value;
        document.body.insertAdjacentHTML('beforeend', '<div>名前を保存しました。</div>');
    };
}
</script>"""


def open_profile(pw, root, show):
    profile = root/"chromium"
    profile.mkdir(mode=0o700, parents=True, exist_ok=True)
    return pw.chromium.launch_persistent_context(
        user_data_dir=str(profile.resolve()), executable_path=shutil.which("chromium"),
        handle_sigint=False, headless=not show, viewport={"width": 900, "height": 960}, locale="ja-JP")


def fake_site(context):
    context.route("**/*", lambda route: route.fulfill(content_type="text/html", body=LOBBY))
    return context.pages[0] if context.pages else context.new_page()


class SessionTest(unittest.TestCase):
    def test_restart(self):
        with tempfile.TemporaryDirectory() as temp, sync_playwright() as pw:
            root = Path(temp)
            ctx = open_profile(pw, root, False)
            try:
                page = fake_site(ctx)
                with patch("builtins.input", side_effect=AssertionError("unexpected prompt")):
                    run_series(page, {}, root, "テスト", 2)
            finally:
                ctx.close()
            ctx = open_profile(pw, root, False)
            try:
                page = fake_site(ctx)
                page.goto(SITE)
                self.assertEqual(page.evaluate("localStorage.games"), "2")
                self.assertEqual(page.evaluate("localStorage.nickname"), "テスト")
            finally:
                ctx.close()
            with (root/"history.csv").open(encoding="utf-8-sig") as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[0]["after"], "1512")
            self.assertEqual(rows[1]["mine"], "410.00")
            self.assertEqual(len(list(root.glob("matches/*/result.png"))), 2)

    def test_stop_during_match(self):
        from duel import play

        def interrupt(*args):
            signal.raise_signal(signal.SIGINT)
            return play(*args)

        previous = signal.getsignal(signal.SIGINT)
        with tempfile.TemporaryDirectory() as temp, sync_playwright() as pw:
            root = Path(temp)
            ctx = open_profile(pw, root, False)
            try:
                page = fake_site(ctx)
                with patch("duel.play", side_effect=interrupt):
                    run_series(page, {}, root, None, 2)
                self.assertEqual(page.evaluate("localStorage.games"), "1")
                self.assertEqual(len(list(root.glob("matches/*/result.png"))), 1)
                self.assertEqual(signal.getsignal(signal.SIGINT), previous)
            finally:
                ctx.close()

    def test_cancelled_series(self):
        with tempfile.TemporaryDirectory() as temp, sync_playwright() as pw:
            root = Path(temp)
            ctx = open_profile(pw, root, False)
            try:
                html = LOBBY.replace("勝ち！", "対戦中止")
                ctx.route("**/*", lambda route: route.fulfill(content_type="text/html", body=html))
                page = ctx.pages[0] if ctx.pages else ctx.new_page()
                with self.assertRaisesRegex(SystemExit, "中止"):
                    run_series(page, {}, root, None, 2)
                self.assertEqual(page.evaluate("localStorage.games"), "1")
            finally:
                ctx.close()

    def test_missing_result(self):
        self.assertIsNone(summary({"rounds": []}))
        self.assertIsNone(summary({"result": "対戦中止"}))
        row = summary({"start": "test", "result": "引き分け", "rating": "レート変動なし"})
        self.assertEqual(row["result"], "引き分け")
        self.assertEqual(row["after"], "")

    def test_rule_refresh(self):
        # Serve the notice on the first entry only, then repeat it on both attempts.
        with tempfile.TemporaryDirectory() as temp, sync_playwright() as pw:
            root = Path(temp)
            ctx = open_profile(pw, root, False)
            try:
                page = ctx.pages[0] if ctx.pages else ctx.new_page()
                html = LOBBY.replace("const games =", """
                    const tries = Number(localStorage.tries || 0)+1;
                    localStorage.tries = tries;
                    if (tries === 1 || localStorage.fail) {
                        document.body.innerHTML = '<p>対戦ルールが変わりました。ページを開き直してください。</p>';
                        return;
                    }
                    const games =""")
                ctx.route("**/*", lambda route: route.fulfill(content_type="text/html", body=html))
                with patch("duel.version", side_effect=["v1", "v1", "v2", "v2", "v2"]):
                    session(page, {}, root)
                self.assertEqual(page.evaluate("localStorage.tries"), "2")
                self.assertEqual(page.evaluate("localStorage.games"), "1")
                page.evaluate("localStorage.fail = 'yes'")
                with patch("duel.version", return_value="v2"), self.assertRaisesRegex(SystemExit, "再申込せず"):
                    session(page, {}, root)
                self.assertEqual(page.evaluate("localStorage.tries"), "3")
                with patch("duel.version", side_effect=["v2", "v2", "v3", "v3", "v3"]), self.assertRaisesRegex(SystemExit, "通知が続く"):
                    session(page, {}, root)
                self.assertEqual(page.evaluate("localStorage.tries"), "5")
                self.assertEqual(page.evaluate("localStorage.games"), "1")
            finally:
                ctx.close()
