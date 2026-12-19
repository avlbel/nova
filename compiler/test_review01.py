"""Protocol invariants. Closed labels are never supplied by the session command."""
from collections import Counter
import unittest

from trials.review import play, score, oracle


class ReviewTests(unittest.TestCase):
    def test_blind_and_balanced(self):
        for rev in (False, True):
            modes = Counter(m for m, r in play.CELLS.values() if rev == r)
            self.assertEqual(modes, {"read": 2, "short": 2, "full": 2})
            packets = {play.handle([], m, rev, ["start"], None) for m in modes}
            self.assertEqual(len(packets), 1)
        self.assertEqual(len(play.TASKS), 12)

    def test_scoring(self):
        self.assertEqual(score.grade(set(), -1), (True, True))
        self.assertEqual(score.grade({0}, -1), (False, False))
        self.assertEqual(score.grade({0}, 0), (True, True))
        self.assertEqual(score.grade({0}, 1), (True, False))
        self.assertEqual(score.grade(set(), 1), (False, False))
        self.assertEqual(score.grade({0}, -2), (True, False))

    def test_bad_submission(self):
        answer = dict.fromkeys(play.TASKS, -1)
        for value in (True, 1.0, -3, 4096, None):
            with self.assertRaises(ValueError):
                play.handle([dict(ok=True, args=["start"])], "read", False, ["first"],
                            answer | {next(iter(answer)): value})

    def test_oracle(self):
        bad = oracle.violations()
        self.assertTrue(any(not xs for xs in bad.values()))
        self.assertTrue(any(xs and min(xs) > 2047 for xs in bad.values()))
        self.assertEqual(set(bad), set(play.TASKS))
        self.assertTrue(all(max(xs, default=0) <= play.TASKS[k].limit for k, xs in bad.items()))
