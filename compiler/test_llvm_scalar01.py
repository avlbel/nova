"""An isolated 0.1 scalar backend. Its tests never require LLD for emitting IR."""

from pathlib import Path
import tempfile
import unittest

from versus_c.llvm01.scalar import lower, Unsupported
from llvm_native import load_library, write_object
from nova01 import Error

HERE = Path(__file__).parent / "versus_c/llvm01"


class ScalarLLVM(unittest.TestCase):
    def test_ir(self):
        text = lower((HERE / "steps.nova").read_text())
        self.assertIn("define i32 @main()", text)
        self.assertIn("define i64 @fn_count", text)
        self.assertIn("@llvm.uadd.with.overflow.i64", text)
        self.assertIn("br i1", text)
        text = lower((HERE / "threshold.nova").read_text())
        self.assertIn("define zeroext i1 @fn_inside", text)
        self.assertIn("i1 zeroext", text)
        self.assertIn("phi i1", text)
        self.assertIn("srem i32", text)
        self.assertNotIn(
            "define i32 @main()", lower("fn neg(a:i32)->i32{return -a}", library=True)
        )

    def test_refuse(self):
        for text in (
            "fn f(v: int[1..7])->usize{return v}",
            "fn f(x:&usize)->usize{return 0}",
            "fn f(b:bool)->usize{if b {var values = Array<usize>()}\nreturn 7}",
            "fn f(x:&Array<usize>)->usize{return x.len}",
            "fn f(s:String)->usize{return s.byte_len}",
            "struct A { n: usize }\nfn f()->usize{let a=A { n:0 }\nreturn a.n}",
        ):
            with self.subTest(text=text):
                with self.assertRaises(Unsupported):
                    lower(text, library=True)
        with self.assertRaises(Error):
            lower("fn main()->i32{return missing}")

    def test_objects(self):
        try:
            load_library()
        except (OSError, ValueError) as e:
            self.skipTest(str(e))
        with tempfile.TemporaryDirectory() as work:
            for name in ("steps", "invoice", "threshold"):
                ir = lower((HERE / f"{name}.nova").read_text())
                out = Path(work) / name
                write_object(ir, out)
                first = out.read_bytes()
                self.assertTrue(first)
                write_object(ir, out)
                self.assertEqual(first, out.read_bytes())
