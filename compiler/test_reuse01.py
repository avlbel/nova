"""Ordered reuse, incomplete answers and conservative refusal."""
import unittest

from impact.paths import cases as prior
from impact.reuse import cases
from impact.reuse.plan import analyze, replay, select
from impact.returns.effects import Trap, MAX
from trials.tasks import render


def custom(body, left="return x", right="return x % 8"):
    def source(target):
        return render(dict(core=target, output=body))
    return analyze(source(left), source(right), "output", "core")


class ReuseTests(unittest.TestCase):
    def test_reads_and_calls(self):
        for mod, name, args in [(prior, "repeat", (317,)), (cases, "same", (317, 317))]:
            p = analyze(*mod.sources(name))
            r = select(p, 1, True, lambda args: {317: (7, 8)})
            self.assertEqual((r.queries, r.visible), ([317], [317]))
            self.assertEqual(r.predictions[317], (14, 16))
            self.assertEqual(replay(p.before, 317, {317: 7})[:2], (14, args))

    def test_missing_partner(self):
        p = analyze(*prior.sources("double"))
        fetch = lambda args: {a: ((7, 8) if a == 463 else (1, 1)) for a in args}
        for cap, joint, hit in [(1, True, False), (2, False, False), (2, True, True)]:
            s = select(p, cap, joint, fetch)
            self.assertEqual(bool(s.visible), hit)
            if hit:
                self.assertEqual(s.queries, [463, 231])
                self.assertEqual(s.visible, [463])
        with self.assertRaises(KeyError):
            replay(p.before, 463, {463: 7})
        with self.assertRaises(ValueError):
            select(p, 1, True, lambda xs: {})

    def test_stops_before_missing_second(self):
        p = analyze(*prior.sources("double"))
        t = Trap("zero divisor", "2:8")
        self.assertEqual(replay(p.before, 9, {9: t})[:2], (t, (9,)))
        self.assertEqual(replay(p.before, 9, {9: 2, 4: t})[:2], (t, (9, 4)))

    def test_reuse_intermediate(self):
        p = custom("let v = core(x)\nlet w = v * 3\nreturn w + w + v")
        self.assertEqual(replay(p.before, 0, {0: 2}), (14, (0,), 3))
        self.assertEqual(replay(p.before, MAX, {MAX: MAX})[:2], (Trap("overflow", "6:9"), (MAX,)))

    def test_refusals(self):
        for name in cases.CASES:
            p = analyze(*cases.sources(name))
            self.assertEqual(bool(p.reason), name in cases.NEGATIVE, (name, p.reason))
        for tail in ["var w = v\nreturn w + v", "return v + core(x + 1)",
                     "return v + core(core(x))", "let w = 3\nreturn v + v"]:
            self.assertTrue(custom("let v = core(x)\n" + tail).reason, tail)
        p = custom("let v = core(x)\nreturn v + v", right="var n = x\nreturn n")
        self.assertTrue(p.reason)
        a,b,e,t = cases.sources("alias")
        self.assertTrue(analyze(a,b.replace("alias + v", "alias - v"),e,t).reason)

    def test_argument_order(self):
        p = analyze(*cases.sources("reverse"))
        self.assertEqual(replay(p.before, 9, {4: 5, 9: 10}), (510, (4, 9), 2))
        p = analyze(*cases.sources("outside"))
        s = select(p, 2, True, lambda args: {4097:(7,8),3097:(26,26)})
        self.assertEqual(s.queries, [4097,3097])
        self.assertEqual(s.visible[0], 97)
        self.assertEqual(replay(p.before, 97, {3097:26,4097:7})[:2], (33, (3097,4097)))

    def test_native_prefixes(self):
        from impact.reuse.trace import traps
        results = traps()
        self.assertEqual(len(results), 7)
        self.assertEqual([r["calls"] for r in results["between"]], [(1,), (1, 0)])
