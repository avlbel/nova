"""Display-only rendering must not turn a refusal or a missed change into approval."""
import unittest

from impact.batch.review import Check, contract, brief
from impact.returns.effects import Trap


def sample(job, before, after):
    row = contract(job, before, after)
    return brief(dict(target="core", status=row["status"], checks=[job.request() | row]))


class BriefTests(unittest.TestCase):
    def test_bad_request(self):
        self.assertEqual(brief(dict(status="unknown", reason="bad input")),
                         "? 0 неизвестно bad input")

    def test_required_and_other(self):
        out = sample(Check("bill", range(3), (2, 9, 3)), [1, 0, 7], [2, 5, 3])
        self.assertEqual(out, "core 1 нарушено\nbill 0..2 нарушено требуется 2=9→3 нет"
                              " получено 2=7→3 прочих 2 пример 0=1→2")

    def test_only_site(self):
        before, after = [Trap("zero divisor", site) for site in ("4:8", "5:8")]
        out = sample(Check("bill", range(1), None), [before], [after])
        self.assertIn("пример 0=zero divisor@4:8→zero divisor@5:8", out)

    def test_success(self):
        out = sample(Check("app", range(9, 10), (9, 5, 4)), [5], [4])
        self.assertEqual(out, "core 1 выполнено\napp 9..9 выполнено требуется 9=5→4 да прочих 0")
