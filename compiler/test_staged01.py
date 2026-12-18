"""Two batches must share a cap, but not knowledge of future answers."""
import unittest

from impact.paths import cases as paths
from impact.returns.effects import MAX, Trap
from impact.reuse.plan import analyze
from impact.reuse.pressure import sources as pressure
from impact.staged import cases
from impact.staged.order import METHODS, schedule
from trials.tasks import render


def trial(plan, mode, cap, changed):
    calls = []

    def fetch(xs):
        calls.append(tuple(xs))
        return {x: (7, 8 if x in changed else 7) for x in xs}
    result = schedule(plan, mode, cap, fetch)
    assert result.batches == calls
    assert len(calls) <= 2 and all(calls)
    assert sum(map(len, calls)) == len(result.selection.queries) <= cap
    return result


class StagedTests(unittest.TestCase):
    def test_two_values(self):
        p = analyze(*paths.sources("double"))
        for mode in METHODS:
            r = trial(p, mode, 2, {463})
            self.assertEqual(r.selection.visible, [] if mode == "flat" else [463])
            if mode in ("confirm", "split"):
                self.assertEqual(r.batches, [(463,), (231,)])
            if mode == "packed":
                self.assertEqual(r.batches, [(463, 231)])

    def test_counterexample(self):
        p = analyze(*pressure(18), "output", "core")
        for mode in METHODS:
            s = trial(p, mode, 64, {532, 1064}).selection
            self.assertEqual(1064 in s.visible, mode != "joint")
            self.assertEqual(len(set(s.queries)), 64)

    def test_feedback(self):
        p = analyze(*cases.sources("middle"))
        a = trial(p, "split", 64, {560})
        b = trial(p, "split", 64, set())
        self.assertEqual(a.batches[0], b.batches[0])
        self.assertEqual(len(a.batches[0]), 32)
        self.assertEqual(a.batches[1][0], 280)
        self.assertNotEqual(a.batches[1], b.batches[1])
        self.assertEqual(a.selection.visible[0], 560)
        self.assertFalse(b.selection.visible)

    def test_no_extra_round_for_same_value(self):
        for name in ("duplicate", "single", "cancel"):
            p = analyze(*cases.sources(name))
            r = trial(p, "split", 64, set(cases.CASES[name].keys))
            self.assertEqual(len(r.batches), 1)
            self.assertEqual(bool(r.selection.visible), name != "cancel")

    def test_budget_edges(self):
        p = analyze(*cases.sources("boundary"))
        for mode in METHODS:
            r = trial(p, mode, 0, {MAX})
            self.assertEqual(r.batches, [])
            self.assertFalse(r.selection.predictions)
            r = trial(p, mode, 301, {MAX})
            self.assertEqual(len(r.selection.queries), 256)
            self.assertEqual(r.selection.coverage, "complete")
            self.assertEqual(r.selection.visible[0], 127)
        r = trial(p, "split", 43, {MAX})
        self.assertIn(MAX, r.batches[0])

    def test_input_validation(self):
        p = analyze(*paths.sources("double"))
        for cap in (True, -1, 1.5):
            with self.assertRaises(ValueError):
                schedule(p, "split", cap, lambda _: {})
        for answer in ({}, {463: (7, 8), 0: (1, 1)}, {463: (1,)}, {463: (True, 1)}, {463: (-1, 1)}):
            with self.assertRaises(ValueError):
                schedule(p, "confirm", 2, lambda _: answer)
        with self.assertRaises(ValueError):
            schedule(p, "unknown", 1, lambda _: {})
        with self.assertRaises(ValueError):
            schedule(analyze(*paths.sources("branch")), "split", 1, lambda _: {})

    def test_equal_answers_do_not_hide_moved_site(self):
        def source(target):
            return render(dict(core=target, output="let v = core(x)\nreturn v / v"))
        p = analyze(source("return x"), source("\nreturn x"), "output", "core")
        for mode in METHODS:
            s = schedule(p, mode, 1, lambda xs: {0: (0, 0)}).selection
            self.assertEqual(s.visible, [0])
            self.assertEqual(s.predictions[0], (Trap("zero divisor", "6:8"), Trap("zero divisor", "7:8")))

    def test_native_diagnostic_prefixes(self):
        from impact.staged.traps import verify
        data = verify()
        self.assertEqual(data["late"]["methods"]["confirm"]["coverage"], "partial")
        self.assertEqual(data["between"]["actual"][0]["calls"], (1,))
