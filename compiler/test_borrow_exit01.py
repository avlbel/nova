"""An exit changes the continuation, not reads on the way to it."""

from itertools import product
import unittest

from nova01 import Compiler, Error
from test_borrow_scope01 import ROW, SETUP

PREFIX = "fn route(flag: bool, other: bool) -> i32 {\n" + SETUP + "    let r = &a[0]\n"
EARLY = (
    PREFIX
    + """    if flag {
        a.remove(0)
        return 12
    }
    return r.id
}
"""
)
LEAVE = (
    PREFIX
    + """    while r.id > 0 {
        if flag {
            a.remove(0)
            break
        }
        return r.id
    }
    return 17
}
"""
)
NEXT = """fn route(flag: bool, other: bool) -> i32 {
    var a = Array<Row>()
    var i = 0
    var acc = 0
    while i < 3 {
        i = i + 1
        a.push(Row { id: i })
        let r = &a[0]
        if flag {
            a.remove(0)
            continue
        }
        acc = acc + r.id
        a.remove(0)
    }
    return acc
}
"""


class Exits(unittest.TestCase):
    def conflict(self, src):
        with self.assertRaises(Error) as caught:
            Compiler(ROW + src).build(True)
        self.assertEqual(caught.exception.code, "E_BORROW")
        return caught.exception

    def test_return(self):
        for text in (
            EARLY,
            EARLY.replace("if flag {", "if flag {} else {"),
            EARLY.replace("return 12", "if other { return 12 } else { return 6 }"),
        ):
            with self.subTest(text=text):
                Compiler(ROW + text).build(True)
        for tail in ("return r.id", "if other { return 12 }", "let x = 12"):
            self.conflict(EARLY.replace("return 12", tail))

    def test_loop_edges(self):
        for text in (LEAVE, NEXT):
            with self.subTest(text=text):
                Compiler(ROW + text).build(True)
        self.conflict(LEAVE.replace("break", "continue"))
        self.conflict(LEAVE.replace("return 17", "return r.id"))
        self.conflict(NEXT.replace("continue", "if other { continue }"))

    def test_witness_after_jump(self):
        for suffix in ("break", "if other { break } else { return 12 }"):
            text = LEAVE.replace("break", suffix).replace("return 17", "return r.id")
            err = self.conflict(text)
            self.assertEqual(err.related[1], dict(role="use", pos="13:12", name="r"))
        err = self.conflict(LEAVE.replace("break", "continue"))
        self.assertEqual(err.related[1], dict(role="loop_use", pos="6:11", name="r"))

    def test_earlier_jump_before_return(self):
        # Dropping the outer continuation just because a block ends with
        # return would silently admit these two programs.
        for jump in ("break", "continue"):
            src = (
                PREFIX
                + """    loop {
        a.remove(0)
        if flag { JUMP }
        return 1
    }
    return r.id
}
"""
            )
            if jump == "continue":
                src = src.replace("loop {", "while r.id > 0 {").replace(
                    "return r.id", "return 2"
                )
            self.conflict(src.replace("JUMP", jump))

    def test_loop_matrix(self):
        # Each leaf leaves the loop, starts another iteration, or returns.
        for (left, right), head, after in product(
            product(("break", "continue", "return 0"), repeat=2),
            (False, True),
            (False, True),
        ):
            loop = "while r.id > 0" if head else "while flag"
            result = "r.id" if after else "1"
            src = (
                PREFIX
                + f"""    {loop} {{
        a.remove(0)
        if other {{ {left} }} else {{ {right} }}
    }}
    return {result}
}}
"""
            )
            need = ("continue" in (left, right) and (head or after)) or (
                "break" in (left, right) and after
            )
            with self.subTest(src=src):
                if need:
                    self.conflict(src)
                else:
                    Compiler(ROW + src).build(True)

    def test_innermost_target(self):
        text = (
            PREFIX
            + """    while r.id > 0 {
        while other {
            a.remove(0)
            break
        }
        return 1
    }
    return r.id
}
"""
        )
        Compiler(ROW + text).build(True)
        self.conflict(text.replace("return 1", "continue"))
