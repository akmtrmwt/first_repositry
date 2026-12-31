import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import tor_duel as tor
from duel import main


class TorDuelTest(unittest.TestCase):
    def test_rejects_regular_firefox(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            exe = root / ("firefox.exe" if os.name == "nt" else "firefox")
            exe.touch()
            (root/"application.ini").write_text("Vendor=Mozilla")
            with patch.dict(os.environ, BIMOJI_TOR_BROWSER=str(exe)), \
                    patch("tor_duel.subprocess.Popen") as start:
                with self.assertRaises(tor.TorError):
                    tor.open_profile()
                start.assert_not_called()

    def test_only_loopback_no_environment_proxy(self):
        b = tor.Browser()
        with patch("tor_duel.connect") as connect:
            with self.assertRaises(tor.TorError):
                b.attach("127.0.0.1:1")
            connect.assert_not_called()
            with patch.object(b, "call", side_effect=[{"capabilities": {}}, {},
                                                      {"contexts": [{"context": "a"}]}]):
                b.attach(40000)
            self.assertEqual(connect.call_args.args, ("ws://127.0.0.1:40000/session",))
            self.assertFalse(connect.call_args.kwargs["proxy"])

    def test_check_fails_closed(self):
        for value in (False, None, "true", 1):
            b = tor.Browser()
            page = Mock(url=tor.CHECK)
            b.pages = [page]
            page.evaluate.return_value = value
            with self.assertRaises(tor.TorError):
                b.verify_tor()
            page.goto.assert_called_once_with(tor.CHECK)

    def test_failed_check_never_enqueues(self):
        with patch("sys.argv", ["duel.py", "--series"]), patch("duel.load_duel", return_value={
                "木": {"speed": 570}}), patch("duel.open_profile", side_effect=tor.TorError("offline")), \
                patch("duel.run_series") as series:
            with self.assertRaisesRegex(SystemExit, "offline"):
                main()
            series.assert_not_called()

    def test_strokes_use_real_pointer_actions(self):
        b = Mock()
        page = tor.Page(b, "tab")
        paper = Mock()
        paper.bounding_box.return_value = dict(x=10, y=20, width=344, height=344)
        page.draw_route(paper, dict(char="木", speed=570, paths=[[[10, 20], [20, 20]], [[60, 60], [80, 90]]]))
        self.assertEqual(b.call.call_count, 2)
        for call in b.call.call_args_list:
            self.assertEqual(call.args, ("input.performActions",))
            actions = call.kwargs["actions"][0]["actions"]
            events = [event for event in actions if event["type"] != "pause"]
            self.assertEqual(events[0]["type"], "pointerMove")
            self.assertEqual(events[1], dict(type="pointerDown", button=0))
            self.assertEqual(events[-1], dict(type="pointerUp", button=0))
            self.assertGreater(sum(e["type"] == "pointerMove" for e in events), 1)

    def test_handwriting_preserves_pace_after_slow_stroke(self):
        browser = Mock()
        page = tor.Page(browser, "tab")
        paper = Mock()
        paper.bounding_box.return_value = dict(x=0, y=0, width=344, height=344)
        row = dict(char="二", source="handwriting", speed=344,
                   paths=[[[25, 30], [75, 30]], [[25, 70], [75, 70]]])
        with patch("tor_duel.time.monotonic", side_effect=[0, 0, .8]):
            self.assertTrue(page.draw_route(paper, row, deadline=9))
        self.assertEqual(browser.call.call_count, 2)
        for call in browser.call.call_args_list:
            actions = call.kwargs["actions"][0]["actions"]
            self.assertEqual(actions[0]["type"], "pointerMove")
            self.assertEqual(actions[1]["type"], "pointerDown")
            self.assertEqual(sum(a["duration"] for a in actions if a["type"] == "pause"), 500)

    def test_verify_then_lobby(self):
        browser = tor.Browser()
        browser.pages = [Mock(url=tor.CHECK)]
        browser.pages[0].evaluate.return_value = True
        browser.verify_tor()
        browser.pages[0].goto.assert_called_once_with(tor.CHECK)
        page = tor.Page(Mock(), "tab")
        page.context.call.return_value = {"contexts": [{"url": "https://example.org/"}]}
        with self.assertRaises(tor.TorError):
            page.open_lobby()


@unittest.skipUnless(os.getenv("BIMOJI_TEST_TOR") == "1", "requires a dedicated Tor Browser installation")
class TorBrowserIntegration(unittest.TestCase):
    def test_local_mouse_and_lobby(self):
        # Never open the game, make an entry, or request a public IP in this test.
        from test_duel_session import LOBBY
        from duel import rating_box, set_name

        with tempfile.TemporaryDirectory() as tmp, patch.object(tor.Browser, "verify_tor"):
            browser = tor.open_profile()
            self.addCleanup(browser.close)
            tab = browser.call("browsingContext.create", type="tab")["context"]
            page = tor.Page(browser, tab)
            page.bring_to_front()
            html = Path(tmp)/"lobby.html"
            html.write_text(LOBBY, encoding="utf8")
            page.goto(html.as_uri())
            page.get_by_text("全国対戦", exact=True).first.click()
            rating_box(page).set_checked(False)
            self.assertFalse(rating_box(page).is_checked())
            page.evaluate("""() => {
                document.body.innerHTML = '<input aria-label="月間ランキング名"><button>月間ランキング名を保存</button><canvas width="340" height="340"></canvas>';
                document.querySelector('button').onclick = () =>
                    document.body.insertAdjacentHTML('beforeend','<p>名前を保存しました。</p>');
                window.points = 0;
                document.querySelector('canvas').onpointermove = e => {
                    if (e.isTrusted && e.buttons === 1) window.points++;
                };
            }""")
            set_name(page, "テスト")
            row = dict(char="木", paths=[[[10, 20], [90, 80]]], speed=570)
            self.assertTrue(page.draw_route(page.locator("canvas"), row))
            self.assertGreater(page.evaluate("()=>window.points"), 0)
            page.screenshot(path=Path(tmp)/"result.png")
            self.assertTrue((Path(tmp)/"result.png").is_file())
