from pathlib import Path
import unittest

from ir01 import checked_graphs
from llvm_backend01 import backend
from syntax01 import Error

HERE = Path(__file__).parent
COMPACT = (HERE / "examples/v01/compact.nova").read_text()
MIXED = (HERE / "versus_c/llvm01/mixed.nova").read_text()


class RecordTests(unittest.TestCase):
    def test_compact(self):
        ir, info = backend.lower(COMPACT)
        self.assertIn("getelementptr { i32, i32 }", ir)
        self.assertIn("i64 8388608, i32 3, i32 34", ir)
        self.assertEqual(info["compact"]["writes"], ["items"])
        self.assertIn("define i64 @fn_compact(ptr", ir)

    def test_padding_and_literal_order(self):
        from llvm_backend01 import records

        ir = records.emit(checked_graphs(MIXED), capacity=3)
        self.assertIn("i64 48, i32 3, i32 34", ir)
        self.assertIn("insertvalue { i8, i32, i64 } poison, i64 7, 2", ir)
        self.assertIn("zext i1", ir)
        self.assertIn("trunc i8", ir)
        self.assertIn("getelementptr { i8, i32, i64 }", ir)
        self.assertNotIn("malloc", ir)
        self.assertEqual(backend.lower(MIXED, capacity=3)[0], ir)

    def test_limit_and_move(self):
        from llvm_backend01 import records

        text = """struct R { a:usize
b:bool
c:usize }
fn main()->i32{
    var t=Array<R>()
    t.push(R{a:1,b:false,c:2})
    t.remove(0)
    return 0
}"""
        graphs = checked_graphs(text)
        ir = records.emit(graphs)
        self.assertIn("i64 8388600, i32 3, i32 34", ir)
        self.assertIn("mul nuw i64", ir)
        self.assertIn(", 24\n", ir)
        for capacity in (0, -1, 2**32, True):
            with self.assertRaises(ValueError):
                records.emit(graphs, capacity=capacity)
        self.assertIn("i64 103079215080,", records.emit(graphs, capacity=2**32 - 1))

    def test_limits(self):
        for text in (
            "struct R { }",
            "struct R { x:int[1..7] }",
            "struct Q { v:usize } struct R { x:Q }",
            "struct R { v:usize } fn f(v:R) -> usize {return v.v}",
            "struct R { v:usize } fn f() -> R {return R{v:1}}",
            "struct R { v:usize } fn f(a:&Array<R>, b:&Array<R>) {}",
        ):
            src = (
                text.replace("} ", "}\n")
                + "\nfn main()->i32 {var a=Array<R>()\n return 0}"
            )
            with self.subTest(src=src):
                checked_graphs(src)
                with self.assertRaisesRegex(Error, "E_LLVM_SCOPE"):
                    backend.lower(src)
        for text in (
            MIXED.replace("set(&mut a)", "var b=Array<R>()"),
            MIXED.replace("set(&mut a)", "let r=&a\n    let n=r.len"),
            MIXED.replace("set(&mut a)", "let r=&a[0]\n    let n=r.ok"),
            MIXED.replace("struct R", "entity R"),
        ):
            with self.subTest(text=text):
                checked_graphs(text)
                with self.assertRaisesRegex(Error, "E_LLVM_SCOPE"):
                    backend.lower(text)
        with self.assertRaisesRegex(Error, "E_LLVM_SCOPE"):
            backend.lower(COMPACT.split("fn main")[0], library=True)
