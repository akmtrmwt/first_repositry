import unittest
from unittest.mock import patch

from audit_windows import replay, verify_listing
from site_catalog import route_id


class WindowsAuditTest(unittest.TestCase):
    def setUp(self):
        self.row = dict(char="教", paths=[[[15, 20], [16, 21]]], speed=570,
                        score=99.80, seconds=.059, lines=1, points=2)
        self.entry = dict(char="教", route_id=route_id(self.row), after="99.80", seconds=".059")

    def test_listing_rejects_mismatch(self):
        rows = {"教": self.row}
        verify_listing(rows, [self.entry])
        for sheet in ([], [self.entry]*2, [dict(self.entry, after="99.79")],
                      [dict(self.entry, seconds=".060")], [dict(self.entry, route_id="old")]):
            with self.subTest(sheet=sheet), self.assertRaises(ValueError):
                verify_listing(rows, sheet)

    @patch("audit_windows.check")
    @patch("audit_windows.bind")
    def test_rejects_replay_drift_and_invalid_inputs(self, bind, check):
        refs = {"教": object()}
        check.return_value = self.row
        self.assertEqual(replay(None, refs, self.row), 99.80)
        check.assert_called_once_with(bind.return_value, "教", self.row["paths"])
        for field in ("score", "speed", "seconds", "lines", "points", None):
            check.return_value = dict(self.row, **{field: 0}) if field else None
            with self.subTest(field=field), self.assertRaises(ValueError):
                replay(None, refs, self.row)
        self.assertEqual(bind.return_value.dispose.call_count, 7)
