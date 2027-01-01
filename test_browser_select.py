import shutil
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from playwright.sync_api import BrowserType, Error
import duel
import series_report
from test_duel_session import fake_site


class BrowserSelectionTest(unittest.TestCase):
    def test_check_uses_tor_by_default_and_never_enqueues(self):
        with patch("sys.argv", ["duel.py", "--check"]), patch("duel.open_profile") as tor, \
                patch("duel.sync_playwright") as chrome, patch("duel.lobby") as lobby, \
                patch("duel.load_duel", return_value={"一": {"speed": 570}}), patch("duel.session") as session:
            page = tor.return_value.pages[0]
            page.get_by_text.return_value.first.is_visible.return_value = False
            duel.main()
            lobby.assert_called_once_with(page)
            tor.return_value.close.assert_called_once()
            chrome.assert_not_called()
            session.assert_not_called()

    def test_chrome_series_uses_dedicated_visible_profile(self):
        with TemporaryDirectory() as tmp, patch("duel.data_dir", return_value=Path(tmp)), \
                patch("duel.open_profile") as tor, patch("duel.sync_playwright") as chrome, \
                patch("duel.load_duel", return_value={"一": {"speed": 570}}), patch("duel.run_series") as run, \
                patch("sys.argv", ["duel.py", "--series", "--browser", "chrome", "--matches", "1"]):
            launch = chrome.return_value.__enter__.return_value.chromium.launch_persistent_context
            duel.main()
            opts = launch.call_args.kwargs
            self.assertEqual(opts["channel"], "chrome")
            self.assertEqual(opts["user_data_dir"], str(Path(tmp).resolve() / "chrome"))
            self.assertFalse(opts["headless"])
            self.assertIs(run.call_args.args[0], launch.return_value.pages[0])
            launch.return_value.close.assert_called_once()
            tor.assert_not_called()

    def test_adaptive_browser_catalog(self):
        for browser, catalog in (("chrome", duel.CHROME_HAND_CATALOG), ("tor", duel.HAND_CATALOG)):
            with TemporaryDirectory() as tmp, patch("duel.data_dir", return_value=Path(tmp)), \
                    patch("duel.browser_page"), patch("duel.run_series"), \
                    patch("duel.load_handwriting") as load, \
                    patch("sys.argv", ["duel.py", "--series", "--adaptive", "--browser", browser]):
                duel.main()
                load.assert_called_once_with(catalog)

    def test_missing_chrome_does_not_switch_to_tor(self):
        with TemporaryDirectory() as tmp, patch("duel.open_profile") as tor, patch("duel.sync_playwright") as chrome:
            launch = chrome.return_value.__enter__.return_value.chromium.launch_persistent_context
            launch.side_effect = Error("not installed")
            with self.assertRaisesRegex(SystemExit, "Google Chrome"), duel.browser_page("chrome", Path(tmp), False):
                self.fail("unexpected browser")
            tor.assert_not_called()

    def test_rankings_use_selected_browser(self):
        context = Mock(pages=[Mock(spec=duel.TorPage)])
        with patch("duel.fetch_chrome") as fetch:
            duel.fetch(context)
            context.pages[0].rankings.assert_called_once()
            fetch.assert_not_called()
            context.pages = [Mock()]
            duel.fetch(context)
            fetch.assert_called_once_with(context)

    def test_report_uses_browser_flag(self):
        with patch("sys.argv", ["series_report.py", "--require-name", "テスト", "--browser", "chrome"]), \
                patch("series_report.browser_page") as browser, patch("series_report.run_series"):
            series_report.main()
            browser.assert_called_once_with("chrome", series_report.data_dir(), True)

    @unittest.skipUnless(shutil.which("chromium"), "requires local Chromium for offline fixture")
    def test_restart_offline(self):
        launch = BrowserType.launch_persistent_context

        def local(engine, **opts):
            self.assertEqual(opts.pop("channel"), "chrome")
            return launch(engine, executable_path=shutil.which("chromium"), **opts)

        with TemporaryDirectory() as tmp, patch.object(BrowserType, "launch_persistent_context", local):
            for expected in (None, "saved"):
                with duel.browser_page("chrome", Path(tmp), False) as page:
                    fake_site(page.context)
                    duel.lobby(page)
                    self.assertEqual(page.evaluate("localStorage.getItem('test')"), expected)
                    page.evaluate("localStorage.setItem('test','saved')")
