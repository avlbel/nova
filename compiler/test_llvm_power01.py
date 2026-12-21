import unittest

from versus_c.llvm01 import divisor, power


def read(index="a[i] % n", bound="n", tail="r", before=""):
    return f"""fn f(a:&Array<usize>)->usize{{
    let n=a.len
    var i:usize=0
    var r:usize=0
    {before}
    while i < {bound} {{
        r=a[{index}]
        i=i+1
    }}
    return {tail}
}}"""


class PowerTests(unittest.TestCase):
    def test_controls(self):
        for mode, copies, checks in (
            ("llvm", 1, 2),
            ("proof", 1, 1),
            ("split", 2, 4),
            ("both", 2, 2),
        ):
            with self.subTest(mode=mode):
                ir = power.lower(read(), mode)
                self.assertEqual(ir.count("getelementptr i64"), copies * 2)
                self.assertEqual(ir.count("call void @abort()"), checks + copies)
                self.assertEqual(ir.count("udiv i64"), 1)
                self.assertEqual(ir.count("mul nuw i128"), 1)
                if copies == 2:
                    self.assertIn("icmp ne i64", ir)
                    self.assertEqual(ir.count("and i64"), 2)
                    self.assertNotIn("sub nuw i64 %r", ir.split("and i64")[0])
        self.assertEqual(power.lower(read(), "llvm"), divisor.lower(read()))

    def test_exact_index(self):
        original = power.lower(read(), "proof")
        for index in ("(a[i]%n)+1", "a[i] % (n+1)", "a[i]%i"):
            code = read(index)
            self.assertEqual(power.lower(code, "proof"), divisor.lower(code))
        self.assertIn("icmp uge", original)
        ir = power.lower(read(tail="a[r%n]", before="r=a[0]"), "both")
        self.assertEqual(ir.count("urem i64"), 1)
        self.assertEqual(ir.count("call void @abort()"), 7)

    def test_refusals(self):
        for text in (
            read(bound="n+1"),
            read("a[i]"),
            read("a[i]%0"),
            read("g(i)%n") + "\nfn g(i:usize)->usize{return i}",
        ):
            self.assertEqual(power.lower(text, "both"), divisor.lower(text))
        with self.assertRaises(ValueError):
            power.lower(read(), "missing")

    def test_mask(self):
        for w in range(1, 9):
            for d in range(1, 1 << w):
                for x in range(1 << w):
                    self.assertEqual(power.model(x, d, w), x % d)

    def test_driver(self):
        from pathlib import Path
        import subprocess as sp
        import tempfile
        import sys

        driver = Path(__file__).parent / "versus_c/llvm01/build.py"
        with tempfile.TemporaryDirectory() as work:
            src = Path(work) / "read.nova"
            text = read("a[i]%n").replace(
                "r=a[a[i]%n]", "if a[i]%11==0 { r=a[a[i]%n] }"
            )
            src.write_text(text)
            out = src.with_suffix(".ll")
            out.write_text("unchanged")
            cmd = [
                sys.executable,
                "-S",
                driver,
                "--library",
                "--emit-llvm",
                src,
                "-o",
                out,
            ]
            for flags in (
                ["--remainder", "proof"],
                ["--borrow", "--remainder", "invalid"],
                ["--borrow", "--prepare-remainder", "--remainder", "mask"],
            ):
                p = sp.run([*cmd, *flags], capture_output=True)
                self.assertNotEqual(p.returncode, 0)
                self.assertEqual(out.read_text(), "unchanged")
            for mode, name in (("proof", "proof"), ("both", "mask")):
                for multiple in (False, True):
                    flags = ["--borrow", "--remainder", name]
                    if multiple:
                        flags.append("--multiple")
                    sp.run([*cmd, *flags], check=True)
                    self.assertEqual(
                        out.read_text(), power.lower(text, mode, multiple=multiple)
                    )
                    self.assertEqual(src.read_text(), text)
