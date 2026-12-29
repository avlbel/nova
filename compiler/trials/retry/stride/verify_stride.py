"""Check the recognition boundary independently of native code generation."""
import unittest
from stride import emit

MINI = """struct R {
    a: usize
    b: usize
    c: usize
}
fn open_r(n: usize) -> R {
    return R { a: n, b: 0, c: 0 }
}
fn transit(x: R, u: usize, v: usize) -> R {
    var y = x
    y.a = y.a + u
    y.b = y.b + v
    return y
}
fn loop_r(first: usize, bound: usize, digits: &Array<usize>) -> R {
    var acc = open_r(first)
    var pos: usize = 0
    while pos < bound {
        let w = digits[3 * pos + 2]
        let z = digits[3 * pos]
        acc = transit(acc, w, z)
        pos = pos + 1
    }
    return acc
}
"""


class Shape(unittest.TestCase):
    def accepted(self, text):
        for mode in ("stock","carry","targeted"):
            old, _ = emit(text,"loop_r",mode,guard=False)
            code, plan = emit(text,"loop_r",mode)
            self.assertTrue(plan)
            self.assertEqual((plan["index"],plan["arithmetic"]),(2,4))
            self.assertTrue("v_bound > v_"+plan["data"]+"->len / 3" in code)
            head = "S_R fn_loop_r("
            slow = old[old.index(head):].replace(head,"static S_R stride_slow_loop_r(",1)
            self.assertIn(slow,code)
            fast = code[code.index(head):]
            self.assertNotIn("index_of(", fast)
            self.assertNotIn("check(",fast)
            self.assertEqual(code.count("stride_slow_loop_r("),2)

    def test_selected(self):
        self.accepted(MINI)
        self.accepted(MINI.replace("pos","cursor").replace("digits","buffer"))
        self.accepted(MINI.replace("3 * pos","pos * 3"))

    def test_refusals(self):
        for before,after in (("3 * pos + 2","3 * pos + 3"),("3 * pos + 2","3 * pos + first"),
                             ("[3 * pos]","[2 * pos]"),("[3 * pos]","[pos]"),
                             ("3 * pos","0 * pos"),("3 * pos","65536 * pos"),
                             ("pos + 1","pos + 2"),("pos < bound","pos <= bound"),
                             ("usize = 0","usize = 1"),("let w","var w"),
                             ("let w","let spare = first\n        let w"),
                             ("&Array<usize>","&mut Array<usize>"),
                             ("    return acc","    let other = acc\n    return other")):
            with self.subTest(after=after):
                text = MINI.replace(before,after)
                self.assertNotEqual(text,MINI)
                for mode in ("stock","carry","targeted"):
                    old,_ = emit(text,"loop_r",mode,guard=False)
                    code,plan = emit(text,"loop_r",mode)
                    self.assertFalse(plan)
                    self.assertEqual(old,code)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    unittest.main()
