"""Only fixed-length, exclusive element writes in the explicit LLVM pilot."""

from pathlib import Path
import unittest

from nova01 import Error
from versus_c.llvm01 import borrow, scalar, write

HERE = Path(__file__).parent / "versus_c/llvm01"
SOURCE = (HERE / "write.nova").read_text()


class WriteTests(unittest.TestCase):
    def test_assignment(self):
        with self.assertRaises(scalar.Unsupported):
            borrow.lower(SOURCE, library=True)
        ir = write.lower(SOURCE)
        reindex = ir.split("define i64 @fn_reindex")[1].split("define i64 @fn_repeat")[
            0
        ]
        self.assertNotIn("noalias", ir)
        self.assertEqual(reindex.count("call i64 @fn_bump"), 1)
        self.assertLess(reindex.index("call i64 @fn_bump"), reindex.index("icmp uge"))
        self.assertLess(
            reindex.index("call {i64, i1} @llvm.uadd"), reindex.index("icmp uge")
        )
        self.assertEqual(reindex.count("icmp uge"), 2)
        self.assertIn("call i64 @fn_peek", reindex)
        self.assertIn("mul i64", write.lower(SOURCE, multiple=True))

    def test_reject(self):
        for text in (
            "fn f(a:&mut Array<usize>){a.push(0)}",
            "fn f(a:&mut Array<usize>){a.truncate(0)}",
            "fn f(a:&mut Array<usize>){a.remove(0)}",
            "fn f(a:&mut Array<i32>){a[0]=1}",
            "fn f(a:&mut Array<usize>,b:&Array<usize>){a[0]=b[0]}",
            "fn f(){var a=Array<usize>()}",
            "fn f(a:&Array<usize>)->&Array<usize>{return a}",
        ):
            with self.subTest(text=text), self.assertRaises(scalar.Unsupported):
                write.lower(text)

    def test_frontend(self):
        for text in (
            "fn f(a:&Array<usize>){a[0]=1}",
            SOURCE + "\nfn f(a:&mut Array<usize>){a[bump(&mut a)]=1}",
        ):
            with self.subTest(text=text), self.assertRaises(Error):
                write.lower(text)

    def test_readonly(self):
        text = (HERE / "borrow.nova").read_text()
        self.assertEqual(write.lower(text), borrow.lower(text, library=True))

    def test_driver(self):
        import subprocess as sp
        import sys
        import tempfile

        with tempfile.TemporaryDirectory() as work:
            dest = Path(work) / "test.ll"
            dest.write_text("unchanged")
            cmd = [
                sys.executable,
                "-S",
                HERE / "build.py",
                "--library",
                "--emit-llvm",
                HERE / "write.nova",
                "-o",
                dest,
            ]
            for flags in (
                [],
                ["--borrow"],
                ["--write", "--borrow"],
                ["--write", "--prepare-remainder"],
                ["--write", "--remainder", "mask"],
            ):
                p = sp.run([*cmd, *flags], capture_output=True)
                self.assertNotEqual(p.returncode, 0)
                self.assertEqual(dest.read_text(), "unchanged")
            for multi in (False, True):
                sp.run(
                    [*cmd, "--write", *(["--multiple"] if multi else [])], check=True
                )
                self.assertEqual(dest.read_text(), write.lower(SOURCE, multiple=multi))
