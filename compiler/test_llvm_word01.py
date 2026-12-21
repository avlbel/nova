import unittest

from test_llvm_cursor01 import CODE
from versus_c.llvm01 import cursor, record_word as word


class WordTests(unittest.TestCase):
    def test_controls(self):
        for mode in word.MODES:
            ir = word.lower(CODE, mode)
            if mode in ("llvm", "both"):
                self.assertEqual(ir, cursor.lower(CODE, mode))
            self.assertEqual("!llvm.loop" in ir, mode in ("single", "combined"))
            packed = mode in ("word", "combined")
            self.assertEqual("lshr i64" in ir, packed)
            self.assertEqual(ir.count(", align 4"), 2 if packed else 0)
            self.assertIn("icmp eq ptr", ir)
            self.assertIn("icmp ne i64", ir)

    def test_fallback(self):
        for old, new in (
            ("id: i32", "id: bool"),
            ("id: i32", "id: usize"),
            (
                "items[write] = item",
                "items[write] = item\n            items[write].id = 0",
            ),
            ("items.truncate(write)", "items.push(items[0])"),
            ("items[write] = item", "items[write] = Item { id: 1, stock: 1 }"),
            ("write + 1", "write + 2"),
        ):
            code = CODE.replace(old, new)
            with self.subTest(code=code):
                self.assertEqual(word.lower(code, "word"), cursor.lower(code, "both"))

    def test_offsets(self):
        swapped = CODE.replace("id: i32\n    stock: i32", "stock: i32\n    id: i32")
        self.assertNotIn("lshr i64", word.lower(swapped, "word"))
        flags = CODE.replace(
            "id: i32", "id: bool\n    b: bool\n    c: bool\n    d: bool"
        ).replace("item.stock > 0", "item.c")
        ir = word.lower(flags, "word")
        self.assertIn(", 16\n", ir)
        self.assertIn("trunc i64", ir)
        self.assertIn("to i1", ir)
