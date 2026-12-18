"""One-call continuation, target-only input selection and sticky diagnostics."""
import unittest

from impact.arguments.cases import sources
from impact.arguments.diversity import control
from impact.returns.effects import analyze, choose, Trap, predict, MAX, rank_bit
from trials.tasks import render


def pair(out, relay="return core(x)", edit="return x % 8"):
    def make(body):
        return render(dict(core=body, relay=relay, out=out))
    return analyze(make("return x"), make(edit), "out", "core")


class ReturnTests(unittest.TestCase):
    def test_mask_and_factor(self):
        for args, width, first in [(sources("crowd"), 2, 32), (control(), 4, 1)]:
            p = analyze(*args)
            values = {x: (x % 32, x % 32 + (x % 32 < width)) for x in range(2048)}
            xs, _ = choose(p, values)
            self.assertEqual(xs[0], first)
            self.assertEqual(len(set(xs)), 3)

    def test_chain_order_and_substitution(self):
        p = pair("return 24 / relay(x / 2)", "return (x % 2) + (11 - core(x))")
        self.assertEqual(p.before.call_at(10), (0, 5))
        self.assertEqual(predict(p, 10, {5: (5, 6)})[0], (3, 4))
        self.assertEqual(predict(p, 10, {5: (12, 12)})[0], (Trap("overflow", "5:19"),)*2)

    def test_first_error_and_position(self):
        p = pair("return relay(x) % x", "return 10 / core(x)", "return x\n")
        self.assertEqual(predict(p, 0, {0: (0, 1)})[0],
                         (Trap("zero divisor", "5:8"), Trap("zero divisor", "9:8")))
        self.assertEqual(predict(p, 0, {0: (0, 0)})[0],
                         (Trap("zero divisor", "5:8"), Trap("zero divisor", "6:8")))
        error = Trap("overflow", "2:8")
        self.assertEqual(predict(p, 0, {0: (error, error)}), ((error, error), 0))

    def test_unknown_and_missing(self):
        for out in ["return relay(x) + relay(x)", "return relay(x) + (1 / x)",
                    "let a = relay(x)\nreturn a", "return relay(x + 1)"]:
            p = pair(out)
            self.assertTrue(p.before.reason)
            with self.assertRaises(ValueError):
                predict(p, 0, {})
            self.assertEqual(choose(p, {4: (1, 2)})[0], [4, 0, 1])
        p = pair("return relay(x)")
        with self.assertRaises(ValueError):
            predict(p, 1, {})
        for bad in (None, -1, MAX+1, True):
            with self.assertRaises(ValueError):
                predict(p, 1, {1: (1, bad)})

    def test_route_and_bypass(self):
        p = pair("if x < 3 { return 7 }\nreturn relay(x) * (x % 4)")
        self.assertEqual(predict(p, 0, {}), (None, 0))
        self.assertEqual(rank_bit(p, {4, 5, 6})[0], [5, 6, 4])
        self.assertEqual(predict(p, MAX, {MAX: (MAX, 0)})[0], (Trap("overflow", "9:8"), 0))

    def test_native_first_trap(self):
        from impact.returns.traps import verify
        records = verify()
        self.assertEqual(len(records), 8)
        self.assertEqual(records["same"]["steps"], 2)
        self.assertEqual(records["two"]["steps"], 3)
        self.assertEqual(records["target"]["steps"], 1)

    def test_shifted_site_visible_even_with_equal_values(self):
        p = pair("return relay(x) / (x % 9)", edit="return x\n")
        order, counts = choose(p, {x: (x, x) for x in range(2048)})
        self.assertEqual(order, [0, 9, 18])
        self.assertEqual(counts["visible"], 228)

    def test_range_write_can_stop_before_call(self):
        from impact.returns.native import run, check
        out = "let y: int[0..7] = x\nreturn relay(y)"
        src = render(dict(core="return x", relay="return core(x)", out=out))
        check(run(src, "out", [8], single=True)[8], Trap("range int[0..7]", "8:20"))
        self.assertIn("range write", pair(out).before.reason)

    def test_bypass_may_still_trap_in_caller(self):
        from impact.returns.native import run, check
        out = "return relay(x) / (x % 2)"
        relay = "if x == 0 { return 7 }\nreturn core(x)"
        for shift in (0, 1):
            src = render(dict(core="return x" + "\n"*shift, relay=relay, out=out))
            check(run(src, "out", [0], single=True)[0], Trap("zero divisor", f"{9+shift}:8"))
        self.assertIn("bypass", pair(out, relay, "return x\n").before.reason)
