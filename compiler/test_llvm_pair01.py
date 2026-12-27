"""One borrowed source and one exclusive destination, only in fixed library code."""

from pathlib import Path
import subprocess as sp
import sys
import tempfile
import unittest

from ir01 import checked_graphs
from llvm_backend01 import backend, external, scalar, write
from syntax01 import Error

HERE = Path(__file__).parent
PAIR = HERE / "versus_c/llvm01/pair.nova"
COPY = "fn copy(a:&Array<usize>, b:&mut Array<usize>){b[0]=a[0]}\n"


class PairTests(unittest.TestCase):
    def test_orders_and_guards(self):
        src = PAIR.read_text()
        ir, info = backend.lower(src, library=True)
        self.assertEqual(ir, external.emit(checked_graphs(src, library=True)))
        self.assertEqual(info["copy_one"]["writes"], ["dst"])
        self.assertIn("call i64 @fn_copy_one(ptr", ir)
        self.assertIn("call i64 @fn_forward(ptr", ir)
        self.assertNotIn("noalias", ir)
        code = ir.split("define i64 @fn_copy_one")[1].split("define i64 @fn_forward")[0]
        self.assertEqual(code.count("icmp uge"), 3)
        check = code.index("call {i64, i1} @llvm.uadd")
        self.assertLess(code.index("icmp uge"), check)
        self.assertLess(check, code.index("icmp uge", check))

    def test_reject_other_profiles(self):
        for text in (
            "fn f(a:&Array<usize>, b:&Array<usize>){}",
            "fn f(a:&mut Array<usize>, b:&mut Array<usize>){}",
            "fn f(a:&Array<usize>, b:&Array<usize>, c:&mut Array<usize>){}",
            "fn f(a:&Array<usize>, b:&mut Array<usize>){b.push(a[0])}",
            "fn f(a:&Array<usize>, b:&mut Array<usize>){b.truncate(0)}",
            "fn f(a:&Array<usize>, b:&mut Array<usize>){b.remove(0)}",
            COPY + "fn extra(a:&mut Array<usize>){a.push(1)}",
            "fn add(a:&mut Array<usize>){a.push(3)}\n"
            "fn f(a:&Array<usize>, b:&mut Array<usize>){add(&mut b)}",
            "fn f(a:&Array<i32>, b:&mut Array<i32>){b[0]=a[0]}",
            "struct T {x:usize}\nfn f(a:&Array<T>, b:&mut Array<T>){}",
        ):
            with self.subTest(text=text):
                checked_graphs(text, library=True)
                with self.assertRaisesRegex(Error, "E_LLVM_SCOPE"):
                    backend.lower(text, library=True)
        with self.assertRaises(scalar.Unsupported):
            write.lower(COPY)
        with self.assertRaisesRegex(Error, "E_LLVM_SCOPE"):
            backend.lower(COPY + "fn main()->i32{return 0}")

    def test_conflict_precedes_lowering(self):
        text = COPY + "fn f(b:&mut Array<usize>){copy(&b,&mut b)}"
        with self.assertRaises(Error) as before:
            checked_graphs(text, library=True)
        with self.assertRaises(Error) as after:
            backend.lower(text, library=True)
        self.assertNotIn("E_LLVM_SCOPE", str(after.exception))
        self.assertEqual(str(before.exception), str(after.exception))

    def test_cli_and_failed_publication(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            out = folder / "result.ll"
            cmd = [sys.executable, "-S", HERE / "nova01.py", "--backend", "llvm",
                   "--library", "--emit-llvm", "-o", out]
            sp.run([*cmd, PAIR], capture_output=True, check=True, timeout=20)
            old = out.read_bytes()
            self.assertEqual(old.decode(), backend.lower(PAIR.read_text(), library=True)[0])
            invalid = folder / "resize.nova"
            invalid.write_text(COPY + "fn f(a:&mut Array<usize>){a.remove(0)}")
            run = sp.run([*cmd, invalid], capture_output=True, timeout=20)
            self.assertEqual(run.returncode, 1)
            self.assertIn(b"E_LLVM_SCOPE", run.stderr)
            self.assertEqual(out.read_bytes(), old)
