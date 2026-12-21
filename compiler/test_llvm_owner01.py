from pathlib import Path
import unittest

from versus_c.llvm01 import owner, scalar, write

HERE = Path(__file__).parent / "versus_c/llvm01"
SOURCE = (HERE / "owner.nova").read_text()


class OwnerTests(unittest.TestCase):
    def test_owner(self):
        with self.assertRaises(scalar.Unsupported):
            write.lower(SOURCE, library=False)
        ir = owner.lower(SOURCE, capacity=3)
        self.assertIn("call ptr @mmap(ptr null, i64 24", ir)
        self.assertEqual(ir.count("call i32 @munmap"), 4)
        self.assertEqual(ir.count("call ptr @memmove"), 1)
        self.assertIn("call i64 @fn_increment(ptr", ir)
        self.assertIn("call i64 @fn_sum(ptr", ir)
        self.assertIn("call ptr @mmap(ptr null, i64 8388608", owner.lower(SOURCE))
        for cap in (0, -1, 2**32, 1.5, True):
            with self.assertRaises(ValueError):
                owner.lower(SOURCE, capacity=cap)

    def test_shared_graph(self):
        from ir01 import optimize

        for text in (SOURCE, (HERE / "stack_loop.nova").read_text()):
            graphs = optimize(text, compact=True, library=False)[1]
            self.assertEqual(owner.emit(graphs), owner.lower(text))
            with self.assertRaises(ValueError):
                owner.emit(graphs, capacity=0)

    def test_reject(self):
        for text in (
            "fn main()->i32{return 0}",
            "fn main()->i32{var a=Array<i32>()\nreturn 0}",
            "fn main()->i32{var a=Array<usize>()\nvar b=Array<usize>()\nreturn 0}",
            "fn main()->i32{if true {var a=Array<usize>()}\nreturn 0}",
            "fn main()->i32{var a=Array<usize>()\nvar b=a\nreturn 0}",
            "fn f(){var b=Array<usize>()}\n" + SOURCE,
            "fn f(a:&mut Array<usize>){a.push(1)}\n" + SOURCE,
        ):
            with self.subTest(text=text), self.assertRaises(scalar.Unsupported):
                owner.lower(text)

    def test_return_after_eval(self):
        text = """fn main()->i32{
    var a=Array<usize>()
    a.push(0)
    if a[0]==0 { return 1 }
    return 2
}"""
        ir = owner.lower(text)
        self.assertLess(ir.index("icmp uge"), ir.index("call i32 @munmap"))
        self.assertEqual(ir.count("call i32 @munmap"), 2)

    def test_driver(self):
        import subprocess as sp
        import sys
        import tempfile

        with tempfile.TemporaryDirectory() as work:
            out = Path(work) / "test.ll"
            out.write_text("unchanged")
            cmd = [
                sys.executable,
                "-S",
                HERE / "build.py",
                HERE / "owner.nova",
                "--emit-llvm",
                "-o",
                out,
            ]
            for flags in (
                [],
                ["--write"],
                ["--stack-capacity", "2"],
                ["--array-stack", "--borrow"],
                ["--array-stack", "--library"],
                ["--array-stack", "--fixed-fields"],
                ["--array-stack", "--remainder", "proof"],
                ["--array-stack", "--stack-capacity", "0"],
                ["--array-stack", "--stack-capacity", "4294967296"],
            ):
                with self.subTest(flags=flags):
                    p = sp.run([*cmd, *flags], capture_output=True)
                    self.assertNotEqual(p.returncode, 0)
                    self.assertEqual(out.read_text(), "unchanged")
            for cap in (None, 1, 3):
                flags = ["--stack-capacity", str(cap)] if cap else []
                sp.run([*cmd, "--array-stack", *flags], check=True)
                self.assertEqual(
                    out.read_text(), owner.lower(SOURCE, capacity=cap or 1048576)
                )
