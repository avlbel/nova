import unittest

from versus_c.llvm01 import borrow, divisor

PROGRAM = """fn f(a:&Array<usize>)->usize{
    let n=a.len
    var i:usize=0
    var r:usize=0
    while i<n {
        let x=a[i]
        if x%11==0 { r=a[x%n]%a.len }
        i=i+1
    }
    return r
}"""


class DivisorTests(unittest.TestCase):
    def test_one_setup(self):
        ir = divisor.lower(PROGRAM, multiple=True)
        self.assertIn("select i1", ir)
        self.assertLess(ir.index("select i1"), ir.index("udiv i64"))
        self.assertEqual(ir.count("udiv i64"), 1)
        self.assertEqual(ir.count("mul nuw i128"), 2)
        self.assertNotIn("urem i64", ir)
        self.assertEqual(ir.count("getelementptr i64"), 2)
        self.assertIn("mul i64", ir)

    def test_reject(self):
        for text in (
            PROGRAM.replace("let n", "var n").replace("%a.len", "%n"),
            PROGRAM.replace("i<n", "i<=n"),
            PROGRAM.replace("x%n", "x%i").replace("%a.len", "%0"),
            PROGRAM.replace("i<n", "i<1"),
            PROGRAM.replace("i=i+1", "loop {break}\n        i=i+1"),
            PROGRAM.replace("x%n", "h(x)%n") + "\nfn h(i:usize)->usize{return i}",
        ):
            with self.subTest(text=text):
                self.assertEqual(divisor.lower(text), borrow.lower(text, library=True))

    def test_no_leakage(self):
        text = PROGRAM.replace("return r", "return r%n")
        ir = divisor.lower(text)
        self.assertEqual(ir.count("urem i64"), 2)
        self.assertEqual(ir.count("mul nuw i128"), 2)

    def test_exhaustive(self):
        for width in range(1, 9):
            for d in range(1, 1 << width):
                for x in range(1 << width):
                    self.assertEqual(divisor.remainder(x, d, width), x % d)
