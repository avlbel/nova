"""An adjacent pair proof must be local, complete and fail closed."""

import unittest
from itertools import product

from ir01 import checked_graphs
from llvm_backend01 import adjacent as al
from versus_c.llvm01 import isolate, short_passes, stage_cases

SRC = stage_cases.sources()["adjacent"]
PRED = "item.stock != items[read + 1].stock"


def candidate(text):
    return al.candidate(checked_graphs(text, library=True))


class Adjacent(unittest.TestCase):
    def test_equivalent_ir(self):
        self.assertEqual(al.PASSES, short_passes.ROUTE.encode())
        fields = ("id", "stock")
        for a, b, op in product(fields, fields, ("!=", "<", ">")):
            text = SRC.replace(PRED, f"item.{a} {op} items[read + 1].{b}")
            with self.subTest(a=a, b=b, op=op):
                ir, selected = isolate.lower(text, 19, "solo")
                self.assertEqual(selected, ("work",))
                self.assertEqual(candidate(text), ir)
                self.assertEqual(ir.count("!llvm.loop !0"), 1)

    def test_bindings(self):
        text = (
            SRC.replace("work", "collect")
            .replace("stock", "time")
            .replace("Item", "Event")
            .replace("items", "events")
            .replace("read", "cursor")
            .replace("write", "kept")
        )
        text = text.replace(
            "var cursor: usize = 0\n    var kept: usize = 0",
            "var kept: usize = 0\n    var cursor: usize = 0",
        )
        self.assertIsNotNone(candidate(text))
        self.assertEqual(candidate(text), isolate.lower(text, 19, "solo")[0])

    def test_reject_effects_and_unsafe_shapes(self):
        for old, new in (
            ("id: i32", "id: bool"),
            ("stock: i32", "stock: i32\n    weight: i32"),
            ("Array<Item>)", "Array<Item>, extra: usize)"),
            ("var read: usize = 0", "var read: usize = 1"),
            ("var write: usize = 0", "var write: usize = 1"),
            ("read < items.len", "read <= items.len"),
            ("items[read]", "items[write]"),
            ("read + 1 <", "read + 2 <"),
            ("&&", "||"),
            ("!=", "=="),
            ("items[read + 1]", "items[read + 2]"),
            ("items[write]", "items[write + 1]"),
            ("items[write] = item", "items[write] = items[read]"),
            ("write = write + 1", "write = write + 2"),
            ("write = write + 1", "write = write + 1\n items.push(item)"),
            (
                "write = write + 1\n        }",
                "write = write + 1\n        } else { return 0 }",
            ),
            ("read = read + 1", "read = read + 2"),
            ("items.truncate(write)", "items.truncate(read)"),
            ("items.truncate(write)", "items.remove(write)"),
            ("return write", "return read"),
            ("return write", "return write + 1"),
        ):
            with self.subTest(change=new):
                text = SRC.replace(old, new)
                self.assertNotEqual(text, SRC)
                self.assertIsNone(candidate(text))

    def test_siblings(self):
        for text in (
            SRC + "fn other() {}",
            "fn f() {}",
            "fn noop(a:&mut Array<usize>) {}",
        ):
            self.assertIsNone(candidate(text))
