"""Acceptance boundary of the opt-in borrowed Array<usize> LLVM path."""

from pathlib import Path
import subprocess as sp
import sys
import tempfile
import unittest
from nova01 import Error
from versus_c.llvm01 import scalar
from versus_c.llvm01.borrow import lower

MODULE = """fn item(xs:&Array<usize>, i:usize)->usize { return xs[i] }
fn check(i:usize, xs:&Array<usize>)->bool {
    return i < xs.len && item(xs,i) % 11 == 0
}
"""


class BorrowLLVM(unittest.TestCase):
    def test_reads(self):
        with self.assertRaises(scalar.Unsupported):
            scalar.lower(MODULE, library=True)
        ir = lower(MODULE, library=True)
        self.assertIn("define i64 @fn_item(ptr %arg0, i64 %arg1)", ir)
        self.assertIn("define zeroext i1 @fn_check(i64 %arg0, ptr %arg1)", ir)
        self.assertEqual(ir.count("call i64 @fn_item("), 1)
        self.assertIn("phi i1", ir)
        self.assertIn("icmp uge i64", ir)
        self.assertLess(ir.index("icmp uge"), ir.index("getelementptr i64"))
        self.assertNotIn("inbounds", ir)
        self.assertNotIn("noalias", ir)
        self.assertIn("urem i64", ir)
        self.assertIn("mul i64", lower(MODULE, library=True, multiple=True))

    def test_first_index(self):
        text = "fn f(a:&Array<usize>,i:usize)->usize{return a[a[i-1]]}"
        ir = lower(text, library=True)
        self.assertEqual(ir.count("icmp uge i64"), 2)
        self.assertLess(ir.index("call {i64, i1} @llvm.usub"), ir.index("icmp uge i64"))
        self.assertLess(ir.index("getelementptr i64"), ir.rindex("icmp uge i64"))

    def test_scalar_unchanged(self):
        text = "fn main()->i32{return 0}"
        self.assertEqual(scalar.lower(text), lower(text))

    def test_cli(self):
        driver = Path(__file__).parent / "versus_c/llvm01/build.py"
        with tempfile.TemporaryDirectory() as work:
            source = Path(work) / "read.nova"
            source.write_text(MODULE)
            dest = source.with_suffix(".ll")
            dest.write_text("unchanged")
            cmd = [
                sys.executable,
                "-S",
                driver,
                "--library",
                "--emit-llvm",
                source,
                "-o",
                dest,
            ]
            for flags in ([], ["--multiple"]):
                p = sp.run([*cmd, *flags], capture_output=True)
                self.assertEqual(p.returncode, 1)
                self.assertIn(b"unsupported param", p.stderr)
                self.assertEqual(dest.read_text(), "unchanged")
            for flags in ([], ["--multiple"]):
                sp.run([*cmd, "--borrow", *flags], check=True)
                self.assertEqual(
                    dest.read_text(), lower(MODULE, library=True, multiple=bool(flags))
                )
            previous = dest.read_bytes()
            source.write_text("fn bad(a:&mut Array<usize>){a[0]=1}")
            p = sp.run([*cmd, "--borrow"], capture_output=True)
            self.assertEqual(p.returncode, 1)
            self.assertIn(b"unsupported param", p.stderr)
            self.assertEqual(dest.read_bytes(), previous)

    def test_refusals(self):
        for body in (
            "fn f(a:&Array<i32>)->i32{return a[0]}",
            "fn f(a:&mut Array<usize>)->usize{return a.len}",
            "fn f(a:&Array<usize>)->&Array<usize>{return a}",
            "fn f(a:&Array<usize>,b:&Array<usize>)->usize{return a.len+b.len}",
            "fn f(a:&Array<usize>)->usize{let b=a\n return b.len}",
            "fn f(a:&Array<usize>)->usize{if false {var xs=Array<usize>()}\nreturn a.len}",
            "fn f(a:&Array<usize>)->&usize{return &a[0]}",
        ):
            with self.subTest(body=body), self.assertRaises(scalar.Unsupported):
                lower(body, library=True)
        with self.assertRaises(Error):
            lower("fn f(a:&Array<usize>){a[0]=1}", library=True)
