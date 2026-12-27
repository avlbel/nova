"""Nonzero usize division is exposed before emission, only after range analysis."""
import unittest

from compiler01 import Compiler
from ir01 import optimize
from propagate01 import Local, Output
from versus_c.prefix.proof import Maps, lower


def module(expr):
    return f"""fn rate(x:usize)->usize {{ return {expr} }}
fn copy(src:&Array<usize>, dst:&mut Array<usize>)->usize {{
    var j:usize = 0
    while j < src.len {{
        dst[j] = rate(src[j])
        j = j + 1
    }}
    return j
}}
"""


class Observe(Local):
    def nonzero_division(self, x, a, b, lhs, rhs):
        self.comp.calls.append((self.function_name, x.args[0], lhs, rhs))
        return super().nonzero_division(x, a, b, lhs, rhs)


class ObserveOutput(Output):
    local_class = Observe

    def prepare(self, graphs):
        self.calls = []
        self.prepared = {k: g.f.comp.program is self.program for k, g in graphs.items()}


class NonzeroTests(unittest.TestCase):
    def test_existing_pipeline(self):
        text = module("((x % 97) / 5 + 13 / x) / 2")
        ordinary, _ = optimize(text, compact=True)
        other, _ = optimize(text, compact=True, _output=ObserveOutput)
        self.assertEqual(other.prepared, {"rate": True, "copy": True})
        self.assertEqual(other.build(True), ordinary.build(True))
        self.assertEqual(other.trace, ordinary.trace)
        self.assertEqual([x[1] for x in other.calls], ["%", "/", "/"])
        self.assertEqual(other.calls[1], ("rate", "/", (0, 96), (5, 5)))

    def test_no_interference(self):
        for text in ("fn c(x:i32)->i32 { return x / 7 }",
                     "fn c(x:usize)->usize { return 7 / x }",
                     "fn c(x:usize)->usize { return x / 0 }"):
            ordinary, _ = optimize(text, compact=True)
            out, _ = optimize(text, compact=True, _output=ObserveOutput)
            self.assertEqual(out.calls, [])
            self.assertEqual(out.build(True), ordinary.build(True))
            self.assertEqual(out.build(True), Compiler(text).build(True))

    def test_local_mode_only(self):
        for flag, value in (("digits", True), ("project", True), ("prove_sum", True),
                            ("prove_count", True), ("fuse_lookup", True), ("stream", True),
                            ("split_frame", True), ("select", True), ("reserve", "view"),
                            ("eliminate", False), ("normalize", False), ("pack", False),
                            ("library", False), ("compact", False)):
            with self.subTest(flag=flag), self.assertRaisesRegex(ValueError, "local"):
                optimize(module("x / 7"), _output=Maps, **{"compact": True, flag: value})

    def test_nested_and_fallback(self):
        original = module("((x % 4294967296) / 3) / 7")
        c, report = lower(original)
        self.assertEqual([r["divisor"] for r in report["copy"]["divisions"]], [3, 7])
        self.assertEqual(c.count(" / (uint32_t)("), 2)
        for text in (module("(x % 4294967297) / 3"), module("(x % 97) / 4"),
                     module("(x % 97) % 3"), module("(x % 97) / x"),
                     original + "fn caller(x:usize)->usize {return rate(x)}"):
            c, report = lower(text)
            self.assertFalse(report["copy"]["applied"])
            self.assertEqual(c, optimize(text, compact=True)[0].build(True))

    def test_changed_program(self):
        old = module("(x % 99) / 3")
        new = module("(x % 4294967297) / 3")
        one = optimize(old, compact=True)[0]
        other = optimize(new, compact=True)[1]
        output = Maps(old, compact=True, _parsed=one.program)
        output.prepare(other)
        self.assertEqual(output.decisions["copy"], {"applied": False, "reason": "revision"})
        self.assertEqual(output.divisions, {})


if __name__ == "__main__":
    unittest.main()
