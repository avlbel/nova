"""Protocol checks for matched transfer examples."""
import unittest

from impact.mixture.cases import corpus, manifest, NOISE, arguments
from impact.reuse.plan import analyze
from impact.guards.study import DOMAIN
from impact.returns.effects import MAX


class MixtureTests(unittest.TestCase):
    def test_pinned_inputs(self):
        from impact.mixture.study import verify_plans
        verify_plans()

    def test_hashes(self):
        manifest_rows = list(manifest())
        self.assertEqual(len(manifest_rows), 1024)
        self.assertEqual(len({(r["before"], r["after"]) for r in manifest_rows}), 1022)
        self.assertEqual([r["number"] for r in manifest_rows], list(range(1024)))

    def test_levels_match(self):
        cases = list(corpus())
        for i in range(0, len(cases), 4):
            part = cases[i:i+4]
            self.assertEqual(tuple(c.noise for c in part), NOISE)
            self.assertEqual(len({(c.family, c.shape, c.key, c.other, c.delta) for c in part}), 1)
            for c, width in zip(part, (0, 23, 97, 0)):
                self.assertEqual(c.hi-c.lo, width)
                if width:
                    self.assertTrue(c.lo <= c.key < c.hi)
            first = part[0]
            self.assertNotEqual(first.key, first.other)
            self.assertTrue(any(first.key == arguments(first.family, x)[first.repetition % 2] for x in DOMAIN))

    def test_endpoints(self):
        cases = list(corpus())
        for c in cases[::33]:
            plan = analyze(*c.sources())
            self.assertFalse(plan.reason, (c, plan.reason))
            for x in (0, 1, 2047, MAX-1, MAX):
                args = tuple(e.value(x) for e in plan.before.arguments)
                self.assertEqual(args, arguments(c.family, x))
                for rev in (0, 1):
                    self.assertTrue(0 <= c.reference(x, rev)[1] <= MAX)
            self.assertTrue(plan.delta.matches(c.key))

    def test_slice(self):
        from impact.mixture.study import selected
        self.assertEqual([c.number for c in selected(10, 12)], [10, 11])
        for a,b in ((-1,10), (6,6), (0,1025)):
            with self.assertRaises(ValueError):
                selected(a,b)
