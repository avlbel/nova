"""An expression is replaceable only when every intermediate is safe at this call."""

import unittest
from random import Random

from nova01 import Compiler
from versus_c.call_range.measure import nova
from versus_c.call_range.project import ProjectCompiler
from versus_c.call_range.width import bound, NarrowCompiler, WordCompiler, MAX32


class WidthTests(unittest.TestCase):
    def compare(self, expr, high, changed):
        src = nova(expr, high)
        base = ProjectCompiler(src)
        old = base.build(True)
        for cls in (NarrowCompiler, WordCompiler):
            alt = cls(src)
            new = alt.build(True)
            self.assertEqual(base.info, alt.info)
            self.assertEqual(base.uses, alt.uses)
            self.assertEqual(base.done["rule"], alt.done["rule"])
            self.assertEqual(changed, old != new)
            self.assertEqual(changed, bool(alt.inlined))
            self.assertEqual(changed, "fn_rule(" not in alt.done["classes"])

    def test_intermediate_boundaries(self):
        for expr, high in [
            ("x + 1", MAX32 - 1),
            ("(x + 23) / 24 * 24", 24575),
            ("x * x", 65535),
            ("999 % (x + 1)", 512),
            ("98 - x", 98),
        ]:
            self.compare(expr, high, True)
        for expr, high in [
            ("x + 1", MAX32),
            ("x / 8", MAX32 + 1),
            ("(x + 23) / 24 * 24", MAX32 - 22),
            ("x * x / 1024", 65536),
            ("x / (x % 3)", 103),
            ("x % x", 15),
            ("x - 1 + (1 / x)", 127),
            ("x + 4294967296", 12),
        ]:
            self.compare(expr, high, False)

    def test_only_one_pure_return(self):
        for replacement in [
            "let a = x + 1\nreturn a",
            "return other(x)",
            "if x == 0 { return 7 }\nreturn x",
        ]:
            src = nova("x", 127).replace("return x\n", replacement + "\n")
            src += "fn other(z: usize) -> usize { return z }\n"
            self.assertEqual(NarrowCompiler(src).build(True), ProjectCompiler(src).build(True))

    def test_nested_and_external(self):
        src = """fn twice(n: usize) -> usize { return n + n }
fn external(n: usize) -> usize { return twice(n) }
fn local(n: usize) -> usize { return twice(twice(n % 512) % 512) }
"""
        c = NarrowCompiler(src)
        c.build(True)
        self.assertEqual(len(c.inlined), 2)
        self.assertEqual(c.done["external"].count("fn_twice("), 1)
        self.assertNotIn("fn_twice(", c.done["local"])

    def test_small_interval_soundness(self):
        rng = Random(191289)
        cases = 0
        for i in range(600):
            op = rng.choice("+-*/%")
            outer = rng.choice("+-*/%")
            a, b = rng.randrange(10), rng.randrange(10)
            code = f"(x {op} {a}) {outer} (x + {b})"
            fn = Compiler(nova(code, 127)).fns["rule"]
            lo, hi = rng.randrange(5), rng.randrange(6, 24)
            proof = bound(fn, (lo, hi))
            if proof is None:
                continue
            cases += 1
            for x in range(lo, hi + 1):

                def checked(left, op, right):
                    value = {
                        "+": lambda: left + right,
                        "-": lambda: left - right,
                        "*": lambda: left * right,
                        "/": lambda: left // right,
                        "%": lambda: left % right,
                    }[op]()
                    self.assertTrue(0 <= value <= MAX32)
                    return value

                actual = checked(checked(x, op, a), outer, x + b)
                self.assertTrue(proof.result[0] <= actual <= proof.result[1])
        self.assertGreater(cases, 200)
