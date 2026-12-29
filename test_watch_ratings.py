import unittest
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory

from watch_ratings import compare, poll, snapshot


def board(rating, month="2026-12"):
    return dict(month=month, top=[
        dict(ref="a", rank=1, name="匿名", value=rating),
        dict(ref="b", rank=2, name="匿名", value=1600),
    ])


class RatingWatchTests(unittest.TestCase):
    def test_ref_and_threshold(self):
        start = snapshot(board(1700), 0)
        self.assertFalse(compare([start], snapshot(board(1749), 600)))
        raw = board(1750)
        raw["top"][0]["name"] = "改名"
        raw["top"].reverse()
        self.assertEqual(compare([start], snapshot(raw, 600)), ["1位 改名 1700→1750 (+50 / 10分)"])

    def test_no_baseline_or_wrong_window(self):
        start = snapshot(board(1700), 0)
        self.assertFalse(compare([], start))
        self.assertFalse(compare([start], snapshot(board(1900), 1200)))
        self.assertFalse(compare([start], snapshot(board(1900, "2027-01"), 600)))
        raw = board(2000)
        raw["top"][0].update(ref="new", name="初参加")
        self.assertFalse(compare([start], snapshot(raw, 600)))

    def test_hourly_no_repeat(self):
        history = [snapshot(board(1700+i*20), i*600) for i in range(6)]
        current = snapshot(board(1820), 3600)
        self.assertEqual(len(compare(history, current)), 1)
        self.assertFalse(compare(history+[current], snapshot(board(1840), 4200)))

    def test_rotating_refs_are_marked_as_tentative(self):
        history = []
        for i, rating in enumerate([3229, 3229, 3245, 3300, 3353, 3409, 3449]):
            raw = board(rating)
            raw["top"][0]["ref"] = str(rating)
            current = snapshot(raw, i * 600)
            alerts = compare(history, current)
            if i == 3:
                self.assertTrue(alerts[0].startswith("【候補】"))
            history.append(current)
        # Reconstruct an hour from stored records without previous alerts.
        for record in history:
            record.pop("hourly", None)
        self.assertIn("+220 / 60分", compare(history[:-1], history[-1])[0])

    def test_bad_board(self):
        raw = board(1700)
        raw["top"][1]["ref"] = "a"
        with self.assertRaises(ValueError):
            snapshot(raw, 0)

    def test_record_and_notify(self):
        with TemporaryDirectory() as folder, patch("watch_ratings.fetch", side_effect=[
                board(1700), board(1750)]), patch("watch_ratings.time.time", side_effect=[
                0, 600]), patch("watch_ratings.notify") as notify:
            root = Path(folder)
            poll(None, root, 50, 100)
            notify.assert_not_called()
            poll(None, root, 50, 100)
            notify.assert_called_once()
            self.assertIn("1700→1750", (root/"alerts.jsonl").read_text(encoding="utf8"))
