"""Fixed corpus, blind ordering, reserve accounting and analytic checks."""
import unittest
from collections import Counter

from impact.transfer.cases import FAMILIES, corpus, manifest, sources, reference
from impact.returns.effects import analyze


class TransferTests(unittest.TestCase):
    def test_strata_and_source_commitment(self):
        cases = list(corpus())
        self.assertEqual(len(set(cases)), 128)
        self.assertEqual(Counter((f, k // 64, d) for f, k, d in cases),
                         Counter({(f, q, d): 2 for f in FAMILIES for q in range(4) for d in (1, 8)}))
        self.assertEqual({(f, k) for f, k, d in cases if d == 1},
                         {(f, k) for f, k, d in cases if d == 8})
        self.assertEqual(len({r["after"] for r in manifest()}), 128)

    def test_branch_boundaries(self):
        self.assertEqual(reference("mixed", 128, 8, 128, 1), (8, 108, 128))
        self.assertEqual(reference("mixed", 128, 8, 384, 1), (8, 0, 128))
        self.assertEqual(reference("blocked", 128, 8, 1024, 1), (0, 7, None))
        self.assertEqual(reference("tariff", 0, 1, 0, 1), (1, 1, 0))
        self.assertEqual(reference("bucket", 255, 8, 2047, 1), (39, 117, 255))
        self.assertEqual(reference("shift", 0, 8, 0, 1), (8, 1, 1))

    def test_known_and_rejected(self):
        for f in FAMILIES:
            effects = analyze(*sources(f, 0, 1))
            self.assertEqual(bool(effects.before.reason), f in ("shift", "local"), f)
            if not effects.before.reason:
                for x in (0, 1, 191, 192, 255, 256, 1023, 1024, 2047):
                    self.assertEqual(effects.before.argument_at(x), reference(f, 0, 1, x, 0)[2])

    def test_visibility_independent_of_order(self):
        from impact.transfer.census import visible_count
        for f in FAMILIES:
            for k in (0, 7, 63, 64, 127, 128, 191, 192, 255):
                for d in (1, 8):
                    count = sum(reference(f, k, d, x, 0)[1] != reference(f, k, d, x, 1)[1]
                                for x in range(2048))
                    self.assertEqual(visible_count(f, k, d), count, (f, k, d))

    def test_reserve_and_missed_priority(self):
        from impact.transfer.study import measure
        rows = {r["method"]: r for r in measure(("mixed", 0, 1))}
        self.assertEqual(rows["scan"]["forecast"], 1)
        self.assertEqual(rows["priority"]["forecast"], 0)
        self.assertEqual(rows["priority"]["found1"], 1)
        self.assertEqual(rows["full"]["queries"], 2048)
        self.assertEqual(rows["priority"]["queries"], 64)
