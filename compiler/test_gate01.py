"""Queue coverage and moved diagnostics, independent of stored scores."""
from itertools import combinations
import unittest

from impact.mixture.gate import prepare
from impact.paths import cases as prior
from impact.reuse.plan import analyze
from impact.staged import cases
from impact.staged.order import schedule
from trials.tasks import render


class GateTests(unittest.TestCase):
    def test_partial_and_complete(self):
        plan = analyze(*prior.sources("double"))
        gate = prepare(plan)
        self.assertEqual(gate.decide(2), "split")
        self.assertEqual(gate.decide(4), "cover")
        self.assertEqual(gate.decide(2048), "same-set")
        self.assertEqual(prepare(analyze(*cases.sources("middle"))).decide(64), "split")
        self.assertEqual(prepare(analyze(*cases.sources("boundary"))).decide(256), "same-set")

    def test_site_shift(self):
        body = "let v = core(x)\nreturn 1 / v + core(x / 2)"
        def source(use_extra):
            extra = "\n" if use_extra else ""
            return render(dict(core=extra+"if x == 463 { return 7 }\nreturn x", output=body))
        before = source(False).replace("return 7", "return 8")
        self.assertEqual(prepare(analyze(before, source(False), "output", "core")).decide(64), "cover")
        self.assertEqual(prepare(analyze(before, source(True), "output", "core")).decide(64), "split")

    def test_subsets(self):
        # For this input the signal set has four candidates with partners near and far.
        body = "let v = core(x)\nreturn v + core(x / 2)"
        def source(n):
            return render(dict(core=f"if x < 4 {{ return {n} }}\nreturn x", output=body))
        plan = analyze(source(1), source(2), "output", "core")
        gate = prepare(plan)
        for cap in (2, 4, 8, 16):
            for size in range(5):
                for subset in combinations(range(4), size):
                    def fetch(args):
                        return {a: (1, 2 if a in subset else 1) for a in args}
                    a = schedule(plan, "packed", cap, fetch).selection
                    b = schedule(plan, "split", cap, fetch).selection
                    if gate.decide(cap) == "same-set":
                        self.assertEqual(set(a.queries), set(b.queries))
                        self.assertEqual((a.predictions, a.xs), (b.predictions, b.xs))
                    if gate.decide(cap) != "split":
                        self.assertTrue(set(b.visible) <= set(a.visible))

    def test_reject_unsupported(self):
        with self.assertRaises(ValueError):
            prepare(analyze(*prior.sources("branch")))

    def test_native_traps(self):
        from unittest.mock import patch
        from impact.staged import traps

        decisions = []
        def observed(plan, method, cap, fetch):
            if method == "split":
                decisions.append(prepare(plan).decide(cap))
            return schedule(plan, method, cap, fetch)

        with patch.object(traps, "schedule", observed):
            controls = traps.verify()
        self.assertEqual(list(controls), ["moved", "between", "late"])
        self.assertEqual(decisions, ["same-set"]*3)
        for control in controls.values():
            def key(method):
                s = control["methods"][method]
                return ({a for batch in s["batches"] for a in batch},
                        s["visible"], s["xs"], s["coverage"])
            self.assertEqual(key("packed"), key("split"))

    def test_zero_and_invalid_limit(self):
        gate = prepare(analyze(*prior.sources("double")))
        self.assertEqual(gate.decide(0), "same-set")
        for cap in (True, -1, 1.5, None):
            with self.assertRaises(ValueError):
                gate.decide(cap)
