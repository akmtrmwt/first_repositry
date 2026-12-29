import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from playwright.sync_api import sync_playwright

from duel import DUEL, capture_rating, RatingGoal, open_profile, rival_rating, run_series
from test_duel_session import LOBBY


def board(*values):
    return {"month": "2026-12", "top": [
        {"rank": i+1, "ref": str(i), "value": v, "name": name}
        for i, (name, v) in enumerate(values)]}


class RatingGoalTests(unittest.TestCase):
    def test_exact_highest(self):
        raw = board(("拓大2", 4000), ("拓大", 3565), ("拓大", 2542))
        self.assertEqual(rival_rating(raw, "拓大"), ("2026-12", 3565))
        with self.assertRaises(ValueError):
            rival_rating(raw, "拓")

    def test_missing_and_unconfirmed(self):
        page = Mock(url=DUEL)
        status = page.locator.return_value
        status.locator.return_value.inner_text.return_value = "1500"
        status.inner_text.return_value = "自分のレート 1500 2試合"
        for rating in [None, 1512]:
            goal = RatingGoal("拓大")
            goal.match_rating = rating
            with patch("duel.fetch", return_value=board(("別人", 1800))):
                self.assertFalse(goal.allow(page, Mock(side_effect=[False, True])))
        status.inner_text.return_value = "初期値"
        with self.assertRaises(SystemExit):
            RatingGoal("拓大").allow(page, lambda: False)

    def test_match_rating_takes_priority_over_lobby(self):
        page = Mock(url=DUEL)
        page.evaluate.return_value = "自分のレート 3566　27試合 自己最高 3600"
        report = {}
        capture_rating(page, report)
        self.assertEqual(report, {"match_rating": 3566, "rating_source": "live"})
        status = page.locator.return_value
        status.locator.return_value.inner_text.return_value = "3550"
        status.inner_text.return_value = "自分のレート 3550 28試合"
        goal = RatingGoal("拓大")
        goal.match_rating = report["match_rating"]
        with patch("duel.fetch", return_value=board(("拓大", 3565))):
            self.assertFalse(goal.allow(page, lambda: False))

    def test_queue_dom_ignores_result_board(self):
        with tempfile.TemporaryDirectory() as temp, sync_playwright() as pw:
            ctx = open_profile(pw, Path(temp), False)
            try:
                page = ctx.pages[0] if ctx.pages else ctx.new_page()
                page.set_content('<h2 role="status">対戦相手を探しています</h2>'
                                 '<aside id="rankings">自分のレート 3566　27試合</aside>')
                report = {}
                capture_rating(page, report)
                self.assertEqual(report["match_rating"], 3566)
                page.set_content('<div class="brush-verdict">勝ち</div>'
                                 '<aside id="rankings">自分のレート 3580　28試合</aside>')
                capture_rating(page, report)
                self.assertEqual(report["match_rating"], 3566)
            finally:
                ctx.close()

    def test_wrong_profile_never_queues(self):
        page = Mock(url=DUEL)
        status = page.locator.return_value
        status.locator.return_value.inner_text.return_value = "1500"
        status.inner_text.return_value = "自分のレート 1500 2試合"
        field = page.get_by_label.return_value
        field.count.return_value = 1
        field.input_value.return_value = "別人"
        with patch("duel.fetch") as fetch, self.assertRaises(SystemExit):
            RatingGoal("拓大", True, "サザエさん症候群なう").allow(page, lambda: False)
        fetch.assert_not_called()
        field.fill.assert_not_called()

    def test_once_still_stops_when_ahead(self):
        page = Mock(url=DUEL)
        status = page.locator.return_value
        status.locator.return_value.inner_text.return_value = "1500"
        status.inner_text.return_value = "自分のレート 1500 2試合"
        with patch("duel.fetch", return_value=board(("拓大", 1499))):
            self.assertFalse(RatingGoal("拓大").allow(page, lambda: False))

    def test_watch_resume_and_watch_again(self):
        # Only a local page is served, no real match or ranking request.
        html = LOBBY.replace("レート 1500 → 1512", "レート '+(games===1?1500:1512)+' → 1512") + """<input aria-label="月間ランキング名" value="サザエさん症候群なう"><div class="brush-rating"><strong></strong>3試合</div>
        <script>document.querySelector('.brush-rating strong').textContent =
        localStorage.games ? '1512' : '1500'</script>"""
        with tempfile.TemporaryDirectory() as temp, sync_playwright() as pw:
            root = Path(temp)
            ctx = open_profile(pw, root, False)
            try:
                ctx.route("**/*", lambda route: route.fulfill(content_type="text/html", body=html))
                page = ctx.pages[0] if ctx.pages else ctx.new_page()
                ratings = [1499, 1500, 1501, 1501, 1511, 1512, 1513]
                with patch("duel.INTERVAL", 0), patch("duel.fetch", side_effect=[
                        board(("拓大", v)) for v in ratings]) as fetch:
                    run_series(page, {}, root, None, 3, RatingGoal("拓大", True, "サザエさん症候群なう"))
                self.assertEqual(page.evaluate("localStorage.games"), "3")
                self.assertEqual(fetch.call_count, 7)
                self.assertEqual(len(list(root.glob("matches/*/result.json"))), 3)
            finally:
                ctx.close()
