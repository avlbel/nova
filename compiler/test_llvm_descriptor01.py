import unittest

from versus_c.llvm01 import descriptor, write
from versus_c.llvm01.borrow import LAYOUT

CODE = """fn apply(a:&mut Array<usize>,i:usize)->usize{
    if i<a.len { a[i]=a[i]+1 }
    return a.len
}"""


class DescriptorTests(unittest.TestCase):
    def test_controls(self):
        for mode, lengths, pointers in (
            ("llvm", 4, 2),
            ("length", 1, 2),
            ("data", 4, 1),
            ("snapshot", 1, 1),
        ):
            with self.subTest(mode=mode):
                ir = descriptor.lower(CODE, mode)
                fields = [s for s in ir.splitlines() if LAYOUT in s]
                self.assertEqual(
                    len([s for s in fields if s.endswith("i32 1")]), lengths
                )
                self.assertEqual(
                    len([s for s in fields if s.endswith("i32 2")]), pointers
                )
                self.assertEqual(ir.count("icmp uge"), 2)
                self.assertIn("@llvm.uadd.with.overflow", ir)
                self.assertNotIn("noalias", ir)
                self.assertLess(ir.index("br i1"), ir.index("getelementptr i64"))
                if mode == "snapshot":
                    self.assertLess(ir.rindex(LAYOUT), ir.index("br i1"))
        self.assertEqual(descriptor.lower(CODE, "llvm"), write.lower(CODE))

    def test_untouched(self):
        for code in (
            "fn f(a:&mut Array<usize>)->usize{return a.len}",
            "fn f(a:&Array<usize>)->usize{return a[0]}",
            "fn g(x:usize)->usize{return x}\nfn f(a:&mut Array<usize>){a[0]=g(a[0])}",
            "fn f(a:&mut Array<usize>)->usize{return 0}",
        ):
            self.assertEqual(descriptor.lower(code, "snapshot"), write.lower(code))
        with self.assertRaises(ValueError):
            descriptor.lower(CODE, "unknown")

    def test_driver(self):
        from pathlib import Path
        import subprocess as sp
        import tempfile
        import sys

        driver = Path(__file__).parent / "versus_c/llvm01/build.py"
        with tempfile.TemporaryDirectory() as work:
            src = Path(work) / "sample.nova"
            out = src.with_suffix(".ll")
            src.write_text(CODE)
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
            for flags in ([], ["--borrow"]):
                p = sp.run([*cmd, *flags, "--fixed-fields"], capture_output=True)
                self.assertNotEqual(p.returncode, 0)
                self.assertEqual(out.read_text(), "unchanged")
            for flags, mode in (([], "llvm"), (["--fixed-fields"], "snapshot")):
                sp.run([*cmd, "--write", *flags], check=True)
                self.assertEqual(out.read_text(), descriptor.lower(CODE, mode))
