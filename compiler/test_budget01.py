"""Hard caps on paired target requests and independent consumer budgets."""
import unittest

from impact.budget.sampling import select, ordering, METHODS, probability
from impact.returns.effects import analyze, Trap
from impact.returns.cases import sources
from trials.tasks import render


def plan(output, old="return x", new="return x % 8", mid="return core(x)"):
    def source(body):
        return render(dict(core=body, mid=mid, output=output))
    return analyze(source(old), source(new), "output", "core")


def equal(args):
    return {a: (a, a) for a in args}


class BudgetTests(unittest.TestCase):
    def test_limit_no_reserve_lookup(self):
        p = plan("return core(x)")
        for method in METHODS:
            for n in (0, 1, 8, 64, 2048):
                log = []

                def fetch(args):
                    log.extend(args)
                    return equal(args)

                result = select(p, method, n, fetch)
                self.assertEqual(len(log), n)
                self.assertEqual(len(set(log)), n)
                self.assertEqual(result.coverage, "complete" if n == 2048 else "partial")
                self.assertEqual(result.visible, [])
                self.assertEqual(len(set(result.xs)), 3)
                if n <= 64:
                    self.assertTrue(set(log).isdisjoint(result.xs))
        for bad in (-1, 1.5, True):
            with self.assertRaises(ValueError):
                select(p, "scan", bad, equal)
        with self.assertRaises(ValueError):
            select(p, "scan", 8, lambda args: {})

    def test_first_appearance_and_split(self):
        args = [7, 0, 3, 5, 1, 2, 4, 6, 8]
        self.assertEqual(ordering(args, "scan"), args)
        self.assertEqual(ordering(args, "split"), [0, 8, 4, 2, 6, 1, 3, 5, 7])
        for method in METHODS:
            for n in range(10):
                self.assertEqual(sorted(ordering(args[:n], method)), sorted(args[:n]))
        p = plan("if x < 5 { return core(x % 2) }\nreturn core(x)")
        self.assertEqual(select(p, "scan", 4, equal).queries, [0, 1, 5, 6])

    def test_all_consumers_of_cached_argument(self):
        p = analyze(*sources("factor"))
        s = select(p, "scan", 1, lambda args: {0: (0, 1)})
        self.assertEqual(s.xs, [1, 2, 3])
        self.assertEqual(s.predictions[0], (0, 0))
        self.assertEqual(s.steps, 8)
        self.assertEqual(s.coverage, "partial")

    def test_complete_even_when_masked_or_bypassed(self):
        p = analyze(*sources("cover"))
        s = select(p, "split", 64, lambda args: {a: (5, 9) for a in args})
        self.assertEqual(s.coverage, "complete")
        self.assertEqual(len(s.predictions), 2048)
        self.assertEqual(s.visible, [])
        p = analyze(*sources("glow"))
        s = select(p, "scan", 8, lambda _: self.fail("no reachable argument"))
        self.assertEqual((s.coverage, s.queries, s.xs), ("complete", [], [0, 1, 2]))

    def test_unknown_does_not_claim_coverage(self):
        p = analyze(*sources("double"))
        for method in METHODS:
            s = select(p, method, 8, lambda args: {a: (a, a + int(a == 4)) for a in args})
            self.assertEqual(s.queries, list(range(8)))
            self.assertEqual((s.coverage, s.reachable, s.visible), ("unknown", None, []))
            self.assertEqual(s.xs, [4, 0, 1])

    def test_first_trap_and_shift(self):
        p = plan("return mid(x) % x", new="return x\n", mid="return 10 / core(x)")
        s = select(p, "scan", 1, equal)
        self.assertEqual(s.predictions[0], (Trap("zero divisor", "5:8"), Trap("zero divisor", "6:8")))
        self.assertEqual(s.visible, [0])
        t = Trap("overflow", "2:8")
        s = select(p, "scan", 1, lambda args: {0: (t, 1)})
        self.assertEqual(s.predictions[0], (t, Trap("zero divisor", "9:8")))
        self.assertEqual(s.steps, 2)

    def test_random_reference(self):
        self.assertEqual(probability(0, 0, 8), 0)
        self.assertEqual(probability(2048, 1, 64), 1/32)
        self.assertAlmostEqual(probability(4, 2, 2), 5/6)
        self.assertEqual(probability(5, 1, 16), 1)

    def test_native_batch_isolation(self):
        from impact.returns.native import compiled
        a, b, _, target = sources("crowd")
        p = analyze(*sources("crowd"))
        with compiled(a, target) as old, compiled(b, target) as new:
            def fetch(args):
                v, w = old(args), new(args)
                return {x: (v[x], w[x]) for x in args}

            self.assertEqual(select(p, "scan", 2, fetch).visible[0], 32)
            limited = select(p, "scan", 1, fetch)
            self.assertFalse(limited.visible)
            self.assertEqual(limited.xs, [32, 64, 96])
            self.assertEqual(fetch((2**64-1,)), {2**64-1: (31, 31)})

    def test_priority_uses_any_witness_not_only_first(self):
        from impact.budget.priority import preference, window
        preferred, checks = preference(analyze(*sources("factor")))
        self.assertEqual(preferred, set(range(512)))
        self.assertEqual(checks, 2048)
        p = analyze(*window())
        preferred, checks = preference(p)
        self.assertEqual(preferred, set(range(0, 2048, 4)))
        self.assertEqual(checks, 1536)
        result = select(p, "scan", 8, equal, preferred=preferred)
        self.assertEqual(result.queries, list(range(0, 32, 4)))
        self.assertEqual(result.xs[0], 1)
