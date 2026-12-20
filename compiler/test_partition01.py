"""Bounds from a repeated immutable operand. The normal checker still runs first."""

import unittest
from nova01 import Compiler, Error
from versus_c.call_range.width import NarrowCompiler
from versus_c.pipeline.measure import TASKS, source
from versus_c.pipeline.partition import SplitCompiler
from versus_c.pipeline.proofs import typed


def function(expr, high=7, kind="let", count=8):
    return f"""fn f(z: usize) -> int[0..{high}] {{
    {kind} x = z % {count}
    let y = {expr}
    return y
}}
"""


class PartitionTests(unittest.TestCase):
    def compare(self, text, count):
        old = NarrowCompiler(text)
        before = old.build(True)
        new = SplitCompiler(text)
        after = new.build(True)
        self.assertEqual(len(new.proofs), count)
        self.assertEqual(new.info, old.info)
        self.assertEqual(before.count("check(") - after.count("check("), count)
        self.assertEqual(before == after, not count)
        return new

    def test_programs(self):
        for task in TASKS:
            result = self.compare(source(task), int(task == "blend"))
            declared = self.compare(typed(task), int(task == "blend"))
            self.assertEqual(len(result.inlined), 0 if task == "stock" else 2)
            self.assertEqual(len(declared.inlined), 2)
            if task == "blend":
                proof = result.proofs[0]
                self.assertEqual((proof.before, proof.after), ((0, 126974), (0, 65535)))
                self.assertEqual(proof.cases, 16)

    def test_limits_and_different_scope(self):
        text = function("x + (7 - x)")
        self.compare(text, 1)
        self.compare(function("x + (31 - x)", 31, count=32), 1)
        self.compare(function("x + (32 - x)", 32, count=33), 0)
        self.compare(function("x + (7 - x)" + " + 0" * 13), 1)
        self.compare(function("x + (7 - x)" + " + 0" * 14), 0)
        two = text.replace(
            "    let x",
            "    if z > 1 {\n        let x = z % 8\n"
            "        let y = x + (7 - x)\n        return y\n    }\n    let x",
        )
        self.compare(
            two.replace("let y = x + (7 - x)\n    return", "let y = z\n    return"), 1
        )

    def test_conservative(self):
        for expr in (
            "x + (8 - x)",
            "x + (7 - x) + z",
            "x + (7 - x) + x / x",
            "x + (7 - x) + (x - 1)",
            "x * 4294967295 / 4294967295 + (7 - x)",
        ):
            self.compare(function(expr), 0)
        self.compare(function("x + (7 - x)", kind="var"), 0)
        self.compare(function("x + (7 - x)", high=6), 0)
        self.compare(function("x + (7 - x)").replace("0..7", "7..9"), 1)
        self.compare(function("x + (7 - x)").replace("0..7", "8..9"), 0)
        self.compare(source("blend").replace("b * w", "b * (w + 1)"), 0)
        self.compare(typed("stock").replace("12285", "12284"), 0)

    def test_rejection_unchanged(self):
        for text in (
            function("x + (7 - x)").replace("0..7", "15..16"),
            function("x + (7 - q)"),
            function("x + (7 - x)").replace("let y", "let x"),
        ):
            errors = []
            for cls in (Compiler, SplitCompiler):
                with self.assertRaises(Error) as cm:
                    cls(text).build(True)
                errors.append(str(cm.exception))
            self.assertEqual(*errors)
