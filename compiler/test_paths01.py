"""Opt-in consumer paths and explicit out-of-table argument accounting."""
import unittest

from impact.arguments.mapping import inverse, MAX
from impact.returns.effects import analyze, predict, Trap
from impact.transfer.cases import sources
from trials.tasks import render


def case(out, **options):
    def make(n):
        return render(dict(core=f"return x % {n}", out=out))
    return analyze(make(7), make(8), "out", "core", **options)


class PathTests(unittest.TestCase):
    def test_isolation(self):
        for family in ("shift", "local"):
            src = sources(family, 173, 1)
            self.assertTrue(analyze(*src).before.reason)
            for flag in ("offsets", "bindings"):
                enabled = (flag == "offsets") == (family == "shift")
                p = analyze(*src, **{flag: True}).before
                self.assertEqual(not p.reason, enabled, (family, flag, p.reason))
                if enabled:
                    self.assertEqual(p.argument_at(172 if family == "shift" else 1384), 173)

    def test_full_domain_bounds(self):
        p = case(f"return core({MAX-7} + x % 8)", offsets=True).before
        self.assertEqual(p.argument_at(MAX), MAX)
        self.assertEqual(p.argument_at(0), MAX-7)
        self.assertEqual(inverse(p, MAX)["status"], "unknown")
        q = case("let a = x / 2 + 1\nreturn core((a % 17) + 32)", offsets=True).before
        self.assertEqual(q.argument_at(MAX), (2**63) % 17 + 32)
        for arg in ("x + 1", f"x % 8 + {MAX-6}", "(x + 1) % 13", "x + x", "x + (x % 2)"):
            self.assertTrue(case(f"return core({arg})", offsets=True).before.reason, arg)

    def test_linear_order(self):
        p = case("let v = core(x)\nlet z = 20 / v\nreturn z - 2", bindings=True)
        self.assertEqual(predict(p, 0, {0: (0, 20)})[0],
                         (Trap("zero divisor", "6:9"), Trap("overflow", "7:8")))
        self.assertEqual(predict(p, 0, {0: (4, 5)})[0], (3, 2))

    def test_reject_unsafe_continuations(self):
        for tail in ("return v + v", "return 1", "return v + core(x)",
                     "if x == 0 { return v }\nreturn 1", "var a = v\nreturn a",
                     "let a = 1 / x\nreturn v + a", "let z = v\nreturn z + v",
                     "let z: int[0..7] = v\nreturn z", "return v + (1 / x)"):
            p = case("let v = core(x)\n" + tail, bindings=True, offsets=True)
            self.assertTrue(p.before.reason, tail)
        p = case("let v: int[0..7] = core(x)\nreturn v", bindings=True)
        self.assertTrue(p.before.reason)

    def test_joint_modes_and_missing_answer(self):
        src = "let a = core(x % 7 + 3010)\nreturn a % 4"
        for flags in ({}, dict(bindings=True), dict(offsets=True)):
            self.assertTrue(case(src, **flags).before.reason)
        both = case(src, bindings=True, offsets=True)
        self.assertEqual(both.before.argument_at(0), 3010)
        with self.assertRaises(ValueError):
            predict(both, 0, {0: (1, 2)})
        self.assertEqual(predict(both, 0, {3010: (5, 6)})[0], (1, 2))

    def test_native_traps(self):
        from impact.paths.traps import verify
        records = verify()
        self.assertEqual(len(records), 7)
        self.assertEqual(records["target"]["steps"], 1)
        self.assertEqual(records["two"]["steps"], 3)
        self.assertIn("overflow", records["sum"]["refusal"])

    def test_mixed_use_and_guards(self):
        def source(n):
            return render(dict(core=f"return x % {n}",
                               relay="if x == 11 { return 12 }\nlet a = core(x / 2)\nreturn 9 - a",
                               out="return relay(11 + (x % 100))"))
        p = analyze(source(2), source(3), "out", "core", offsets=True, bindings=True)
        self.assertIsNone(p.before.argument_at(0))
        self.assertEqual(p.before.argument_at(1), 6)
        self.assertEqual(predict(p, 1, {6: (1, 2)})[0], (8, 7))
