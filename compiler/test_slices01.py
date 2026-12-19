"""An arithmetic projection is eligible only after all usual Nova checks."""

import unittest
from nova01 import Compiler
from versus_c.slices.lower import Experiment


def module(expr, kind="usize"):
    return f"fn work(x: {kind}, y: {kind}) -> {kind} {{\n return {expr}\n}}\n"


class SlicesTests(unittest.TestCase):
    def test_select_and_refuse(self):
        for expr, mask, offset in [
            ("x % 8 + x / 16 % 8 * 16", 119, 0),
            ("7 + (x / 8 % 4 * 8 + x % 4) + 2", 27, 9),
            ("x % 2 + x / 256 * 256 + 4096", 2**64 - 255, 4096),
            ("x % 8 + x / 2147483648 % 16 * 2147483648", 7 + 15 * 2**31, 0),
        ]:
            c = Experiment(module(expr))
            text = c.build(True)
            self.assertEqual((c.joins[-1].mask, c.joins[-1].offset), (mask, offset))
            self.assertIn(f"& ((size_t)UINT64_C({mask}))", text)
        for expr in (
            "x % 4 + x % 8",
            "x % 8 + x / 4 * 4",
            "x % 4 + y / 4 * 4",
            "x % 3 + x / 4 * 4",
            "x % 2 + x / 4 % 2 * 8",
            "x % 2 + x / 0 * 4",
            "x % 2 + (x + 1) / 4 * 4",
            "x % 4 + 8",
            "x % 2 + x / 4 % 3 * 4",
        ):
            c = Experiment(module(expr))
            self.assertEqual(c.build(True), Compiler(module(expr)).build(True))
            self.assertFalse(c.joins)

    def test_other_types_and_effects(self):
        expr = "x % 4 + x / 8 * 8"
        for text in (
            module(expr, "i32"),
            "fn side(x: usize) -> usize { return x }\n" + module("side(x) % 4 + side(x) / 8 * 8"),
        ):
            c = Experiment(text)
            self.assertEqual(c.build(True), Compiler(text).build(True))
            self.assertFalse(c.joins)

    def test_overflow_checks_remain(self):
        text = module("4096 + x % 2 + x / 256 * 256")

        def guards(c):
            return [r for r in c.build(True).splitlines() if r.startswith("check(")]

        old = guards(Compiler(text))
        self.assertTrue(old)
        self.assertEqual(guards(Experiment(text)), old)

    def test_two_errors_in_order(self):
        import subprocess as sp
        import signal
        import tempfile
        from pathlib import Path

        high = "(4096 + x % 4 + x / 256 * 256)"
        for expr, reason in [
            (high + " + (1 / y)", "overflow"),
            ("(1 / y) + " + high, "zero divisor"),
        ]:
            src = module(expr)
            outputs = []
            with tempfile.TemporaryDirectory() as d:
                for cls in (Compiler, Experiment):
                    code = cls(src).build(True) + "int main(void){return fn_work(SIZE_MAX,0);}\n"
                    exe = Path(d) / "app"
                    sp.run(
                        ["cc", "-O3", "-std=c11", "-x", "c", "-", "-o", exe],
                        cwd=d,
                        input=code.encode(),
                        check=True,
                        timeout=30,
                    )
                    p = sp.run([exe], cwd=d, capture_output=True, timeout=30)
                    self.assertEqual(p.returncode, -signal.SIGABRT)
                    self.assertFalse(p.stdout)
                    self.assertIn(reason, p.stderr.decode())
                    outputs.append(p.stderr)
            self.assertEqual(*outputs)

    def test_projection_oracle(self):
        from versus_c.slices.check import formulas

        for width in (32, 64):
            for expr, mask, offset in formulas(width):
                c = Experiment(module(expr))
                c.build(True)
                self.assertEqual(
                    (c.joins[-1].mask & (2**width - 1), c.joins[-1].offset), (mask, offset)
                )

    def test_select_whole_sum(self):
        from versus_c.slices.selection import Select

        prefix = "x % 2 + x / 4 % 2 * 4"
        for expr in (
            prefix + " + x / 8 * 8 + 4096",
            "4096 + x / 8 * 8 + (" + prefix + ")",
            prefix + " + y",
        ):
            text = module(expr)
            c = Select(text)
            self.assertEqual(c.build(True), Compiler(text).build(True))
            self.assertFalse(c.joins)
        text = module(prefix + " + x / 8 % 4 * 8")
        self.assertEqual(Select(text).build(True), Experiment(text).build(True))

    def test_select_does_not_undo_previous_statement(self):
        from versus_c.slices.selection import Select

        text = """fn work(x: usize) -> usize {
            let lo = x % 2 + x / 4 % 2 * 4
            let hi = x % 2 + x / 8 * 8 + 4096
            return lo + hi
        }"""
        c = Select(text)
        out = c.build(True)
        self.assertEqual([r.mask for r in c.joins], [5])
        self.assertIn("& ((size_t)UINT64_C(5))", out)
        self.assertNotEqual(out, Compiler(text).build(True))

    def test_exact_choice_and_archives(self):
        from versus_c.slices.measure import HIGH, suite, HERE
        from versus_c.slices.selection import check
        from versus_c.slices.transfer import suite as transfer

        study = suite()
        for k, case in study.cases.items():
            check(case.kernels["mask"].text, k not in HIGH)
        self.assertEqual(len(study.replay(HERE / "native")), 156)
        new = transfer()
        for k, case in new.cases.items():
            check(case.kernels["mask"].text, k != "tag")
        self.assertEqual(len(new.replay(HERE / "transfer")), 126)
