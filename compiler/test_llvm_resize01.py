from pathlib import Path
import unittest

from ir01 import checked_graphs
from llvm_backend01 import backend, owner, scalar
from syntax01 import Error

HERE = Path(__file__).parent / "versus_c/llvm01"
SOURCE = (HERE / "resize.nova").read_text()


class ResizeTests(unittest.TestCase):
    def test_resize(self):
        graphs = checked_graphs(SOURCE)
        with self.assertRaises(scalar.Unsupported):
            owner.emit(graphs, capacity=2)
        ir = owner.emit(graphs, capacity=2, resize=True)
        grow = ir.split("@fn_grow(")[1].split("}\n")[0]
        self.assertIn("icmp uge i64", grow)
        self.assertIn(", 2\n", grow)
        self.assertIn("getelementptr { ptr, i64, i64, i64 }", grow)
        self.assertEqual(ir.count("call ptr @mmap("), 1)
        self.assertEqual(ir.count("call ptr @memmove("), 1)
        self.assertNotIn("call i32 @munmap", grow)

    def test_backend(self):
        ir, info = backend.lower(SOURCE, capacity=2)
        self.assertIn("@fn_grow", ir)
        self.assertEqual(info["grow"]["writes"], ["a"])
        self.assertTrue(info["grow"]["may_trap"])
        self.assertEqual(info["update"]["writes"], ["a"])
        self.assertEqual(
            ir, owner.emit(checked_graphs(SOURCE), capacity=2, resize=True)
        )

    def test_outside_root(self):
        helper = SOURCE.split("fn main")[0]
        with self.assertRaisesRegex(Error, "E_LLVM_SCOPE"):
            backend.lower(helper + "fn main()->i32{return 0}")
        library, _ = backend.lower(helper, library=True)
        self.assertIn("icmp eq ptr", library)
        self.assertNotIn("@mmap", library)
        with self.assertRaisesRegex(Error, "E_BORROW"):
            checked_graphs(SOURCE.replace("grow(&mut a, size)", "grow(&mut a, a.len)"))
        with self.assertRaises(Error):
            checked_graphs(SOURCE.replace("grow(a: &mut", "grow(a: &"))
        with self.assertRaises(scalar.Unsupported):
            owner.emit(
                checked_graphs(
                    SOURCE.replace(
                        "a.push(value)", "var b=Array<usize>()\n    a.push(value)"
                    )
                ),
                resize=True,
            )

    def test_original_object_input(self):
        text = (HERE / "owner.nova").read_text()
        graphs = checked_graphs(text)
        self.assertEqual(owner.emit(graphs), owner.emit(graphs, resize=True))
