"""Proof and refusal tests for two isolated LLVM lowering choices."""

import unittest
from random import Random

from versus_c.llvm01.loops import TOP, coefficients, lower

PROGRAM = """fn f(x:usize)->usize {
    let n = x % 4
    var acc:usize = 0
    var i:usize = 0
    while i < n {
        i = i + 1
        if i % 3 == 0 { continue }
        acc = acc + i
    }
    return acc
}"""


class LoopLLVM(unittest.TestCase):
    def test_explicit_mode(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        import subprocess
        import sys

        script = Path(__file__).parent / "versus_c/llvm01/build.py"
        with TemporaryDirectory() as work:
            source = Path(work) / "unit.nova"
            source.write_text(PROGRAM)
            out = source.with_suffix(".ll")
            for mode in ("llvm", "multiple"):
                args = ["--multiple"] if mode == "multiple" else []
                subprocess.run(
                    [
                        sys.executable,
                        "-S",
                        script,
                        "--library",
                        "--emit-llvm",
                        *args,
                        source,
                        "-o",
                        out,
                    ],
                    check=True,
                )
                self.assertEqual(out.read_text(), lower(PROGRAM, mode))

    def test_limit(self):
        for base in (0, TOP - 6, TOP - 5, TOP):
            text = PROGRAM.replace("acc:usize = 0", f"acc:usize = {base}")
            self.assertEqual(
                lower(text, "sum").count("add nuw i64"), int(base <= TOP - 6)
            )
        for mode, add, count in (
            ("llvm", 0, 0),
            ("sum", 1, 0),
            ("multiple", 0, 1),
            ("both", 1, 1),
        ):
            ir = lower(PROGRAM.replace("acc", "due"), mode)
            self.assertEqual(ir.count("add nuw i64"), add)
            self.assertEqual(ir.count("mul i64"), count)

    def test_keep(self):
        for old, new in (
            ("x % 4", "x"),
            ("x % 4", "x % 0"),
            ("let n", "var n"),
            ("i < n", "i <= n"),
            ("i + 1", "i + 2"),
            ("i:usize = 0", "i:usize = 1"),
            ("i = i + 1", "if i == 0 { continue }\n        i = i + 1"),
            ("acc = acc + i", "acc = acc + i\n        acc = acc + i"),
            ("acc = acc + i", "loop { acc = acc + i\n break }"),
            ("acc = acc + i", "acc = acc + i\n        i = i - 1"),
            ("acc = acc + i", "acc = acc + n"),
            ("while i", "acc = x\n    while i"),
        ):
            with self.subTest(new=new):
                self.assertNotIn("add nuw", lower(PROGRAM.replace(old, new), "sum"))
        call = "fn g(a:usize)->usize{return a}\n" + PROGRAM.replace("x % 4", "g(x) % 4")
        self.assertNotIn("add nuw", lower(call, "sum"))

    def test_multiple(self):
        for expr, ok in (
            ("x % 13 == 0", True),
            ("x % 3 != 0", True),
            ("x % 6 == 0", False),
            ("x % 1 == 0", False),
            ("x % 0 == 0", False),
            ("x % x == 0", False),
            ("x % 7 == 1", False),
            ("x % 5 > 0", False),
        ):
            ir = lower("fn f(x:usize)->bool{return " + expr + "}", "multiple")
            self.assertEqual("mul i64" in ir, ok)
            self.assertEqual("urem i64" in ir, not ok)
        for d in ("-3", "3"):
            ir = lower(f"fn f(x:i32)->bool{{return x % {d} == 0}}", "both")
            self.assertIn("srem i32", ir)
        ir = lower("fn f(x:usize)->bool{return (x + 1) % 3 == 0}", "both")
        self.assertEqual(ir.count("call {i64, i1} @llvm.uadd."), 1)
        self.assertLess(ir.index("call {i64, i1} @llvm.uadd."), ir.index("mul i64"))

    def test_coefficients(self):
        for w in range(2, 11):
            size = 1 << w
            for d in range(3, size, 2):
                k, limit = coefficients(d, w)
                self.assertTrue(
                    all(((x * k) % size <= limit) == (x % d == 0) for x in range(size))
                )
        rng = Random(201295)
        for d in [3, 5, 7, 2**32 - 1, 2**63 + 1, TOP] + [
            rng.randint(1, TOP // 2) * 2 + 1 for _ in range(256)
        ]:
            k, limit = coefficients(d)
            for x in (
                0,
                1,
                d - 1,
                d,
                d + 1,
                TOP,
                TOP - 1,
                TOP - TOP % d,
                rng.getrandbits(64),
            ):
                if x <= TOP:
                    self.assertEqual((x * k) & TOP <= limit, x % d == 0)
