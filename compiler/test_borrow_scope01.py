"""Lexical ends of borrows. Real uses in calls and on loop edges must remain."""

from itertools import product
import unittest

from nova01 import Compiler, Error

ROW = "struct Row { id: i32 }\n"
SETUP = """    var a = Array<Row>()
    a.push(Row { id: 9 })
"""
NAME = """fn r() -> i32 { return 12 }
fn by_name() -> i32 {
    var a = Array<i32>()
    a.push(9)
    let r = &a[0]
    a.remove(0)
    return r()
}
"""
BLOCK = (
    """fn by_block(flag: bool) -> i32 {
"""
    + SETUP
    + """    if flag {
        let r = &a[0]
        a.remove(0)
    }
    a.push(Row { id: 7 })
    let r = &a[0]
    return r.id
}
"""
)
LOCAL = """fn by_loop(n: usize) -> i32 {
    var a = Array<Row>()
    var i: usize = 0
    var value = 0
    while i < n {
        a.push(Row { id: 9 })
        let r = &a[0]
        value = value + r.id
        a.remove(0)
        i = i + 1
    }
    return value
}
"""


class Scope(unittest.TestCase):
    def borrow(self, text):
        with self.assertRaises(Error) as caught:
            Compiler(text).build(True)
        self.assertEqual(caught.exception.code, "E_BORROW")
        return caught.exception

    def test_examples(self):
        for text in (NAME, ROW + BLOCK, ROW + LOCAL):
            with self.subTest(text=text):
                Compiler(text).build(True)

    def test_incoming_borrow(self):
        # The nested branch has no local declaration of r.
        src = ROW + "fn f(flag: bool) -> i32 {\n" + SETUP
        src += """    let r = &a[0]
    if flag {
        if true {
            a.remove(0)
        }
    }
    return r.id
}
"""
        e = self.borrow(src)
        self.assertEqual((e.pos, e.related[1]["pos"]), ("8:13", "11:12"))

    def test_method_receiver(self):
        text = """fn f() -> i32 {
    var a = Array<i32>()
    a.push(9)
    let r = &mut a
    a.remove(0)
    r.remove(0)
    return 0
}
"""
        self.assertEqual(self.borrow(text).related[1]["pos"], "6:5")

    def test_read_in_call_argument(self):
        source = ROW + "fn r(x: i32) -> i32 { return x }\n"
        source += "fn f() -> i32 {\n" + SETUP + "    let r = &a[0]\n    a.remove(0)\n"
        for arg in ("r.id", "r(r.id)", "1 + r.id"):
            with self.subTest(arg=arg):
                err = self.borrow(source + "    return r(" + arg + ")\n}")
                self.assertEqual(err.related[1]["pos"], f"8:{14 + arg.index('r.id')}")

    def test_repeated_scope(self):
        for op, borrow, action, use in product(
            ("if true", "while false", "if false {} else"),
            ("&", "&mut "),
            ("remove", "truncate"),
            (False, True),
        ):
            src = ROW + "fn f() -> i32 {\n" + SETUP
            src += f"{op} {{\nlet r = {borrow}a[0]\na.{action}(0)\n"
            if use:
                src += "let next = r.id\n"
            src += "}\na.push(Row { id: 7 })\nlet r = &a[0]\nreturn r.id\n}"
            with self.subTest(src=src):
                if use:
                    self.assertEqual(self.borrow(src).related[1]["pos"], "8:12")
                else:
                    Compiler(src).build(True)
