import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from playwright.sync_api import sync_playwright

from duel import DUEL, RatingGoal, open_profile, rival_rating, run_series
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
        for expected in [None, 1512]:
            goal = RatingGoal("拓大")
            goal.expected = expected
            with patch("duel.fetch", return_value=board(("別人", 1800))):
                self.assertFalse(goal.allow(page, Mock(side_effect=[False, True])))
        status.inner_text.return_value = "初期値"
        with self.assertRaises(SystemExit):
            RatingGoal("拓大").allow(page, lambda: False)

    def test_tie_then_continue_then_stop(self):
        # Only a local page is served, no real match or ranking request.
        html = LOBBY + """<div class="brush-rating"><strong></strong>3試合</div>
        <script>document.querySelector('.brush-rating strong').textContent =
        localStorage.games ? '1512' : '1500'</script>"""
        with tempfile.TemporaryDirectory() as temp, sync_playwright() as pw:
            root = Path(temp)
            ctx = open_profile(pw, root, False)
            try:
                ctx.route("**/*", lambda route: route.fulfill(content_type="text/html", body=html))
                page = ctx.pages[0] if ctx.pages else ctx.new_page()
                ratings = [1499, 1500, 1513, 1511]
                with patch("duel.INTERVAL", 0), patch("duel.fetch", side_effect=[
                        board(("拓大", v)) for v in ratings]) as fetch:
                    run_series(page, {}, root, None, 3, RatingGoal("拓大", True))
                self.assertEqual(page.evaluate("localStorage.games"), "2")
                self.assertEqual(fetch.call_count, 4)
                self.assertEqual(len(list(root.glob("matches/*/result.json"))), 2)
            finally:
                ctx.close()
