from pathlib import Path
import unittest

from ir01 import checked_graphs
from llvm_backend01 import backend, write
from syntax01 import Error

HERE = Path(__file__).parent
COMPACT = (HERE / "examples/v01/compact.nova").read_text().split("fn main")[0]
PUSH = "fn add(a:&mut Array<usize>, value:usize) {a.push(value)}"


class ExternalTests(unittest.TestCase):
    def test_compact(self):
        ir, info = backend.lower(COMPACT, library=True)
        self.assertIn("define i64 @fn_compact(ptr", ir)
        self.assertIn("getelementptr { i32, i32 }", ir)
        self.assertIn("icmp eq ptr", ir)
        self.assertIn("getelementptr { ptr, i64, i64, i64 }", ir)
        self.assertNotIn("mmap", ir)
        self.assertNotIn("noalias", ir)
        self.assertEqual(info["compact"]["writes"], ["items"])

    def test_push(self):
        from llvm_backend01 import external

        ir = external.emit(checked_graphs(PUSH, library=True))
        self.assertLess(
            ir.index("icmp eq ptr"), ir.index("getelementptr { ptr, i64, i64, i64 }")
        )
        self.assertIn("icmp ne i64", ir)
        self.assertIn("sub i64", ir)
        self.assertIn("icmp ugt i64", ir)
        self.assertEqual(ir, backend.lower(PUSH, library=True)[0])

    def test_unchanged(self):
        code = (HERE / "versus_c/llvm01/write.nova").read_text()
        self.assertEqual(write.lower(code), backend.lower(code, library=True)[0])

    def test_outside(self):
        with self.assertRaises(ValueError):
            backend.lower(COMPACT, library=True, capacity=2)
        for text in (
            COMPACT + PUSH,
            COMPACT + "fn local(){var b=Array<Item>()}",
            "fn both(a:&Array<usize>, b:&mut Array<usize>){b.push(a[0])}",
            "fn local(a:&mut Array<usize>){let b=&mut a\n b.push(5)}",
            "fn add(a:&mut Array<i32>, x:i32){a.push(x)}",
        ):
            with self.subTest(text=text):
                checked_graphs(text, library=True)
                with self.assertRaisesRegex(Error, "E_LLVM_SCOPE"):
                    backend.lower(text, library=True)
