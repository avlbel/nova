from pathlib import Path
import unittest

from ir01 import checked_graphs
from llvm_backend01 import backend
from versus_c.llvm01 import cursor

CODE = (
    (Path(__file__).parent / "examples/v01/compact.nova")
    .read_text()
    .split("fn main")[0]
)
STORE = "items[write] = item"
INC = "write = write + 1"
STEP = "read = read + 1"


class CursorTests(unittest.TestCase):
    def plan(self, code):
        graph = checked_graphs(code, library=True)["compact"]
        return cursor.plan(graph)

    def test_controls(self):
        plan = self.plan(CODE)
        self.assertEqual(len(plan.indices), 1)
        self.assertEqual(len(plan.increments), 1)
        ordinary = backend.lower(CODE, library=True)[0]
        self.assertEqual(cursor.lower(CODE, "llvm"), ordinary)
        for mode, guards, adds, lengths in (
            ("llvm", 2, 2, 4),
            ("fields", 2, 2, 2),
            ("bound", 1, 1, 3),
            ("both", 1, 1, 2),
        ):
            ir = cursor.lower(CODE, mode)
            self.assertEqual(ir.count("icmp uge i64"), guards)
            self.assertEqual(ir.count("call {i64, i1} @llvm.uadd"), adds)
            self.assertEqual(
                sum(
                    "getelementptr { { ptr," in s
                    and s.endswith(", i32 0, i32 1")
                    and s.count("i32 ") == 2
                    for s in ir.splitlines()
                ),
                lengths,
            )
            self.assertIn("icmp eq ptr", ir)
            self.assertIn("icmp ne i64", ir)
            self.assertNotIn("noalias", ir)

    def test_refusal(self):
        for old, new in (
            (INC, INC + "\n            " + INC),
            (INC, "write = write + 2"),
            (INC, INC + "\n            continue"),
            (STEP, "if read>0 {" + STEP + "}"),
            (STEP, "while false {" + STEP + "}\n        " + STEP),
            (STEP, "items.truncate(0)\n        " + STEP),
            ("write: usize = 0", "write: usize = 1"),
            ("read < items.len", "read <= items.len"),
            ("read < items.len", "read < 10"),
            (STORE, "items[write+1] = item"),
            ("let item", "write=1\n        let item"),
            ("while read", "write=2\n    while read"),
        ):
            code = CODE.replace(old, new)
            with self.subTest(code=code):
                self.assertIsNone(self.plan(code))
                self.assertEqual(
                    cursor.lower(code, "both"), backend.lower(code, library=True)[0]
                )
        moved = CODE.replace(STORE, INC).replace(
            INC + "\n        }", STORE + "\n        }"
        )
        self.assertIsNone(self.plan(moved))
        call = "fn one()->usize{return 1}\n" + CODE.replace(INC, "write=write+one()")
        self.assertIsNone(self.plan(call))

    def test_scope_and_order(self):
        code = CODE.replace(INC, INC + "\n            " + STORE).replace(
            "return write", "return items.len"
        )
        self.assertEqual(len(self.plan(code).indices), 1)
        ir = cursor.lower(code, "both")
        self.assertEqual(ir.count("icmp uge i64"), 2)
        self.assertGreater(ir.rindex("load i64"), ir.rindex("store i64"))
        code = (
            CODE.replace("read", "src")
            .replace("write", "dst")
            .replace("stock", "remaining")
            .replace("items", "rows")
        )
        self.assertEqual(len(self.plan(code).indices), 1)
