"""Protocol controls for the optional three-build Goose study."""
from collections import Counter
import unittest

from versus_c.goose.series import plan, ROUNDS, comparisons, audit_rows, body, counts


class GooseStudyTests(unittest.TestCase):
    def test_schedule(self):
        rows = list(plan())
        self.assertEqual(len(rows), 96*ROUNDS)
        self.assertEqual(rows, list(plan()))
        pairs = comparisons()
        self.assertEqual(len(set(pairs)), 96)
        self.assertEqual(Counter((pair, flip) for _, _, pair, flip in rows),
                         Counter({(p, b): ROUNDS//2 for p in pairs for b in (0, 1)}))
        self.assertEqual(counts("short"), 2000)
        self.assertEqual(counts("random"), 50)

    def test_reject_partial_or_invalid(self):
        with self.assertRaises((ValueError, AssertionError)):
            audit_rows([])
        with self.assertRaises((ValueError, AssertionError)):
            audit_rows([{"round": "1"}]*7680)

    def test_body(self):
        chunk = b"static gs_u64 report_g(void *events_g_data, int64_t n) {\n    return 0;\n}\n"
        self.assertEqual(body(b"preamble\n"+chunk+b"suffix\n"), chunk)
        for invalid in (b"", chunk+chunk, chunk[:-3]):
            with self.assertRaises(ValueError):
                body(invalid)
