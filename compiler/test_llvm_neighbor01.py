import unittest

from versus_c.llvm01 import neighbor, stage_cases

CODE = stage_cases.sources()["adjacent"]


class NeighborTests(unittest.TestCase):
    def test_independent(self):
        for text in (CODE, CODE.replace("read", "pos").replace("stock", "key")):
            for mode in ("route", *neighbor.CANDIDATES):
                ir = neighbor.Profile().lower(text, mode)
                with self.subTest(mode=mode):
                    narrow = mode in ("narrow", "joint")
                    trim = mode in ("trim", "joint")
                    self.assertEqual(ir.count("lshr i64"), 2 - narrow)
                    self.assertEqual("load i32, ptr" in ir, narrow)
                    self.assertEqual("sub nuw i64" in ir, trim)
                    self.assertEqual("phi i1" in ir, not trim)

    def test_refuse_trim(self):
        for old, new in (
            ("return write", "return read"),
            ("let item = items[read]", "let item = items[read + 1]"),
            ("read + 1 <", "read + 2 <"),
            ("read + 1 <", "write + 1 <"),
            ("< items.len &&", "< items.len ||"),
            ("< items.len &&", "< items.len + 1 &&"),
            ("}\n        read =", "} else { return 7 }\n        read ="),
            ("let item", "items[read] = items[0]\n        let item"),
            ("let item", "items.truncate(read)\n        let item"),
        ):
            self.assertIn(old, CODE)
            text = CODE.replace(old, new)
            p = neighbor.Profile()
            with self.subTest(old=old, new=new):
                self.assertEqual(p.lower(text, "trim"), p.lower(text, "route"))
                self.assertEqual(p.lower(text, "joint"), p.lower(text, "narrow"))

    def test_access(self):
        p = neighbor.Profile()
        text = CODE.replace("items[read + 1]", "items[read + 2]")
        ir = p.lower(text, "joint")
        self.assertIn("icmp uge i64", ir)
        self.assertIn("load i32, ptr", ir)
        flags = stage_cases.sources()["flags"].replace(
            "if item.enabled", "if items[read].enabled"
        )
        ir = p.lower(flags, "narrow")
        self.assertIn("load i8, ptr", ir)
        self.assertIn("trunc i8", ir)
        padded = CODE.replace("id: i32", "id: bool")
        self.assertEqual(p.lower(padded, "joint"), p.lower(padded, "route"))

    def test_exact_current_read(self):
        p = neighbor.Current()
        self.assertIn("icmp uge", p.lower(CODE, "joint"))
        self.assertNotIn("icmp uge", p.lower(CODE, "current"))
        for old, new in (
            ("return write", "return read"),
            ("let item = items[read]", "let item = items[read + 1]"),
        ):
            text = CODE.replace(old, new)
            self.assertEqual(p.lower(text, "current"), p.lower(text, "joint"))
        for text in (
            CODE.replace("return write", "let x = items[write]\n    return write"),
            CODE.replace("items[read + 1]", "items[read + 2]"),
        ):
            self.assertEqual(p.lower(text, "current").count("icmp uge"), 1)
