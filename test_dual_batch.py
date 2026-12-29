import unittest

from dual_batch import selected


class SelectionTest(unittest.TestCase):
    def test_conditions(self):
        candidate = dict(score=99.34, before=99.34, share=.55, focus=.28,
                         layout=99.341, agreement=99.35)
        self.assertTrue(selected(candidate))
        for change in [dict(share=.54), dict(focus=.27), dict(before=99.33),
                       dict(layout=99.42), dict(agreement=99.41),
                       dict(before=99.5, score=99.5)]:
            with self.subTest(change=change):
                self.assertFalse(selected(dict(candidate, **change)))
