"""Structural refusal cases. None may silently drop a previous check."""
import unittest
from unittest.mock import patch

import bound
import bound_edges as edges


class Proof(unittest.TestCase):
    def fallback(self,before,after):
        text = edges.PROGRAM.replace(before,after,1)
        self.assertNotEqual(text,edges.PROGRAM)
        old,plan = edges.word(text,"run")
        self.assertTrue(plan)
        self.assertEqual(bound.emit(text,"run"),(old,{}))

    def test_owner(self):
        for before,after in (
                ("i < count","i <= count"),("i < count","i < count + 1"),
                ("i: usize = 0","i: usize = 1"),("i = i + 1","i = i + 2"),
                ("mode = (mode","i = 0\n        mode = (mode"),
                ("mode = (mode","state.visits = 7\n        mode = (mode")):
            with self.subTest(edit=after):
                self.fallback(before,after)

    def test_init(self):
        self.fallback("visits: 0","visits: a")
        self.fallback("visits: 0","visits: 1")
        self.fallback("return R {","let copied = a\n    return R {")

    def test_writes(self):
        for expr in ("y.visits + 2","y.ticks + 1","y.visits - 1","1"):
            with self.subTest(expr=expr):
                self.fallback("y.visits + 1",expr)
        self.fallback("y.visits = 0","y.visits = amount")
        self.fallback("y.offset = y.offset","y.visits = y.visits + 1\n    y.offset = y.offset")

    def test_caller_and_callee(self):
        self.fallback("y.a = y.a - 1","y.visits = y.visits + 1\n    y.a = y.a - 1")
        self.fallback("mode = (mode","state = seed(a, b, ticks)\n        mode = (mode")

    def test_owner_alias(self):
        text = edges.PROGRAM.replace("mode = (mode","let ref = &state\n        mode = (mode")
        stock = bound.passing.Compiler(text,opt_ranges=True).build(library=True)
        self.assertEqual(bound.emit(text,"run"),(stock,{}))

    def test_direct_literal(self):
        text = edges.PROGRAM.replace("var state = seed(a, b, ticks)",
            "var state = R { a: a, b: b, ticks: ticks, last: 99, visits: 0, repeats: 0, offset: 1 }")
        _,plan = bound.emit(text,"run")
        self.assertEqual(plan["fields"],["visits"])

    def test_nested_and_early(self):
        # The nested scale call can run twice in one transition.
        text = edges.PROGRAM.replace("y.visits = 0","y.visits = y.visits + 1")
        _,plan = bound.emit(text,"run")
        self.assertEqual(plan["fields"],["visits"])
        self.assertEqual(plan["removed"],3)
        text = text.replace("offset: 18446744073709551614","offset: 0")
        _,plan = bound.emit(text,"run")
        self.assertEqual(plan["fields"],["offset","visits"])

    def test_names(self):
        text = edges.PROGRAM
        for a,b in (("visits","items"),("step","process"),("run","entry"),
                    ("seed","init"),("count","total"),("mark","first"),("credit","last_update")):
            text = text.replace(a,b)
        _,plan = bound.emit(text,"entry")
        self.assertEqual(plan["fields"],["items"])

    def test_preserve_existing(self):
        with patch.object(bound,"proof",side_effect=bound.passing.Skip):
            text = edges.PROGRAM
            expected,_ = edges.word(text,"run")
            self.assertEqual(bound.emit(text,"run"),(expected,{}))

    def test_corruption(self):
        old,_ = edges.word(edges.PROGRAM,"run")
        info = bound.emit(edges.PROGRAM,"run")[1]["sites_by_field"]
        line = next(m[0] for m in bound.UPDATE.finditer(old) if m[2]=="visits")
        for changed in ("",line+"\n"+line,line.replace("f_visits","f_offset"),
                        line.replace("UINT64_C(1)","UINT64_C(2)"),line.replace("15:16","1:1")):
            with self.assertRaises(bound.passing.Skip):
                bound.remove(old.replace(line,changed,1),info)


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    unittest.main()
