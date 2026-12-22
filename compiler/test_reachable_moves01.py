"""A transfer blocks a later use only if that arm reaches the use."""

from itertools import product
import unittest

from nova01 import Compiler, Error

EARLY = """fn read(left: bool) -> i32 {
    var a = Array<i32>()
    a.push(7)
    if left {
        let b = a
        return b[0]
    }
    a.push(5)
    return a[1]
}
"""
LIMIT = """fn limited(early: bool, more: bool) -> i32 {
    var a = Array<i32>()
    a.push(11)
    if early {
        let b = a
        return b[0]
    }
    if more {
        var other = Array<i32>()
        other.push(13)
        return other[0]
    }
    return 17
}
"""


def four(actions):
    # The choices are independent of the compiler's representation of blocks.
    rows = ["fn pick(a: Array<i32>, x: bool, y: bool) -> usize {", "if x {"]
    expected = []
    for i, action in enumerate(actions):
        if i == 2:
            rows.append("} else {")
        rows.append("if y {" if i % 2 == 0 else "} else {")
        if action != "keep":
            rows.append("let b = a")
            if action == "stop":
                rows.append("return b.len")
            else:
                expected.append(f"{len(rows)}:9")
        if i % 2:
            rows.append("}")
    rows += ["}", "return a.len", "}"]
    return "\n".join(rows), expected


class ReachingMoves(unittest.TestCase):
    def error(self, source, code):
        with self.assertRaises(Error) as caught:
            Compiler(source).build(True)
        self.assertEqual(caught.exception.code, code)
        return caught.exception

    def test_paths(self):
        for choices in product(("keep", "move", "stop"), repeat=4):
            text, sites = four(choices)
            with self.subTest(choices=choices):
                if sites:
                    err = self.error(text, "E_MOVE")
                    self.assertEqual([x["pos"] for x in err.related], sites)
                elif choices == ("stop",) * 4:
                    self.assertEqual(
                        self.error(text, "E_TYPE").message, "unreachable statement"
                    )
                else:
                    Compiler(text).build(True)

    def test_keep_storage_decision(self):
        c = Compiler(LIMIT)
        c.build(True)
        self.assertEqual(
            [b["above"] for b in c.info["limited"]["placement"]], [None, None]
        )
        self.assertEqual(c.lanes["Array<i32>"], 2)

    def test_return_in_then_or_else(self):
        Compiler(EARLY).build(True)
        Compiler(EARLY.replace("if left {", "if left {} else {")).build(True)

    def test_keep_llvm_scope(self):
        from llvm_backend01 import backend

        with self.assertRaises(Error) as caught:
            backend.lower(EARLY, library=True)
        self.assertEqual(caught.exception.code, "E_LLVM_SCOPE")

    def test_transfer_before_condition(self):
        src = """fn pred(a: Array<i32>) -> bool { return a.len == 0 }
fn f(a: Array<i32>) -> usize {
if pred(a) { return 0 }
return a.len
}"""
        self.assertEqual(self.error(src, "E_MOVE").related[0]["pos"], "3:9")
        before = EARLY.replace("if left {", "let x=a\n    if left {").replace(
            "let b = a", "let b = x"
        )
        self.assertEqual(self.error(before, "E_MOVE").related[0]["pos"], "4:11")

    def test_second_transfer(self):
        src = """fn select(x: Array<i32>, left: bool) -> Array<i32> {
if left { return x }
return x
}"""
        Compiler(src).build(True)
        src = src.replace(
            "if left { return x }", "if left { let b=x\nreturn b }\nlet c=x"
        )
        self.assertEqual([s["pos"] for s in self.error(src, "E_MOVE").related], ["4:7"])

    def test_two_names(self):
        text = """fn f(a: Array<i32>, b: Array<i32>, flag: bool) -> usize {
if flag { let x=a
return x.len }
let y=b
return a.len
}"""
        Compiler(text).build(True)
        self.assertEqual(
            self.error(text.replace("return a.len", "return b.len"), "E_MOVE").related[
                0
            ]["name"],
            "b",
        )

    def test_loop_exits(self):
        for action in ("continue", "break"):
            text = f"""fn f(flag: bool) -> i32 {{
loop {{
    var a=Array<i32>()
    a.push(1)
    if flag {{ let b=a
        {action} }}
    return a[0]
}}
"""
            if action == "break":
                text += "return 2\n"
            Compiler(text + "}").build(True)
        external = "fn f(a: Array<i32>) { loop { let b=a\nbreak } }"
        self.assertEqual(self.error(external, "E_MOVE").related[0]["role"], "loop")

    def test_exclusive_still_live(self):
        src = """fn f(flag: bool) -> i32 {
var a = Array<i32>()
a.push(3)
let r=&mut a
if flag { let b=r
return b[0] }
return r[0]
}"""
        Compiler(src).build(True)
        err = self.error(src.replace("return r[0]", "a.remove(0)\nreturn r[0]"), "E_BORROW")
        self.assertEqual(err.pos, "7:1")

    def test_check_arm_before_join(self):
        bad = EARLY.replace("return b[0]", "return a[0]")
        self.assertEqual(self.error(bad, "E_MOVE").pos, "6:16")
