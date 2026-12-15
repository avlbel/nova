"""Range declarations, contract boundaries and path-local proofs."""
import subprocess
import tempfile
import unittest
from pathlib import Path

from nova01 import Compiler, Error


class Intervals(unittest.TestCase):
    def run_c(self, src, probe, trap=None, compact=True):
        code = Compiler(src, opt_ranges=True, compact=compact).build(True)
        with tempfile.TemporaryDirectory() as d:
            subprocess.run(["cc", "-std=c11", "-O2", "-pedantic-errors",
                            "-x", "c", "-", "-o", "app"], cwd=d,
                           input=code + probe, text=True, check=True)
            result = subprocess.run(["./app"], cwd=d, capture_output=True,
                                    text=True, timeout=5)
            if trap:
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("Nova trap: " + trap, result.stderr)
            else:
                self.assertEqual(result.returncode, 0, result.stderr)
        return code.split(" fn_run(")[-1]

    def test_bad_types(self):
        for t in ("int[8..7]", "int[-1..7]", "int[1..18446744073709551616]",
                  "int[1.2]", "Array<int[1..2]>"):
            with self.subTest(t=t), self.assertRaises(Error):
                Compiler(f"fn run(n: {t}) {{}}").build(True)

    def test_static(self):
        for row in ("let x: int[0..7] = 8", "let x: int[0..7] = n + 8",
                    "let x: int[1..7] = n % 1", "let x: int[0..7] = 0 - 1",
                    "let x: int[0..7] = n - 9", "run2(9)",
                    "var v: int[0..2] = 1\nv = 3"):
            with self.subTest(row=row), self.assertRaisesRegex(Error, "E_RANGE_WRITE"):
                Compiler("fn run2(x: int[0..7]) {}\nfn run(n: int[0..7]) {\n"
                         + row + "\n}").build(True)

    def test_subtraction(self):
        src = """fn run(e: int[0..7], d: int[0..3]) -> int[0..7] {
    if e >= d {
        let v = e - d
        return v
    }
    return 0
}"""
        code = self.run_c(src, """int main(void) {
    for(int e=0;e<8;e++) for(int d=0;d<4;d++)
        if(fn_run(e,d)!=(e>=d?e-d:0)) return 1;
    return 0;
}""")
        self.assertNotIn('"overflow"', code)
        self.assertEqual(code.count('"range int['), 2)  # external inputs
        self.run_c(src, "int main(void){fn_run(8,0);}", "range")
        self.run_c(src.replace("e >= d", "e >= 1"),
                   "int main(void){fn_run(1,2);}", "overflow")

    def test_bounds(self):
        src = """fn run(e: int[0..7], d: int[0..3]) -> int[0..7] {
    let v = e + d
    return v
}"""
        code = self.run_c(src, "int main(void){return fn_run(4,3)!=7;}")
        self.assertEqual(code.count('"range int['), 3)
        self.run_c(src, "int main(void){fn_run(5,3);}", "range")
        src = src.replace("let v", "if e <= 4 {\nlet v").replace("return v", "return v\n}\nreturn 0")
        code = self.run_c(src, "int main(void){return fn_run(4,3)!=7;}")
        self.assertEqual(code.count('"range int['), 2)

    def test_dont_leak(self):
        for body in ("if n <= 7 { let a: int[0..7] = n }\nreturn n",
                     "var x = n\nif x <= 7 {\nx = 9\nreturn x\n}\nreturn n",
                     "if n == 9 { let x: usize = 0 }\nlet x = n\nreturn x"):
            self.run_c("fn run(n: usize) -> int[0..7] {\n" + body + "\n}",
                       "int main(void){fn_run(9);}", "range")

    def test_loop(self):
        self.run_c("""fn run() -> int[0..7] {
    var x: int[0..7] = 0
    while x < 9 {
        x = x + 1
    }
    return x
}""", "int main(void){fn_run();}", "range")

    def test_else(self):
        for lo in (0,1):
            src = """fn run(e: int[LOW..7]) -> int[LOW..7] {
    if e == 1 { return 1 } else { return e - 1 }
}""".replace("LOW", str(lo))
            code = self.run_c(src, "int main(void){return fn_run(2)!=1;}")
            self.assertEqual('"overflow"' in code, not lo)
            if not lo:
                self.run_c(src, "int main(void){fn_run(0);}", "overflow")

    def test_field_and_borrow(self):
        src = """struct S { x: int[1..7] }
fn write(s: &mut S, n: usize) { s.x = n }
fn run(n: usize) -> usize {
    var s = S { x: 1 }
    write(&mut s, n)
    return s.x
}"""
        self.run_c(src, "int main(void){return fn_run(7)!=7;}")
        self.run_c(src, "int main(void){fn_run(0);}", "range")
        with self.assertRaises(Error):
            Compiler(src.replace("x: 1", "x: 8")).build(True)

    def test_store(self):
        src = """entity E {
    id: usize
    key: usize
    x: int[1..7]
}
fn run(n: usize) -> usize {
    var s = Store<E>(1)
    let h = s.create(E { id: 1, key: 0, x: 2 })
    s.set_x(h, n)
    return s.read(h).x
}"""
        for compact in True,False:
            code = Compiler(src, compact=compact).build(True)
            self.assertEqual("uint8_t f_x" in code, compact)
            self.run_c(src, "int main(void){return fn_run(7)!=7;}", compact=compact)
            for x in (0,8,257):
                self.run_c(src, f"int main(void){{fn_run({x});}}", "range", compact)

    def test_no_implicit_i32_conversion(self):
        with self.assertRaisesRegex(Error, "expected usize"):
            Compiler("fn run(x: i32) -> int[0..7] { return x }").build(True)

    def test_numeric_limits(self):
        src = """fn run(n: int[0..18446744073709551615]) -> int[0..7] {
    return (n + 1) % 8
}"""
        self.run_c(src, "int main(void){fn_run(SIZE_MAX);}", "overflow")
        self.run_c(src, "int main(void){return fn_run(7)!=0;}")
        for expr in ("7 % 4", "1 / 0", "7 * 3", "7 / 2"):
            with self.assertRaisesRegex(Error, "E_RANGE_WRITE"):
                Compiler("fn run() -> int[0..2] { return " + expr + " }").build(True)

    def test_conjunction_and_scope(self):
        src = """fn run(n: usize) -> int[1..7] {
    if n > 0 && n < 8 { return n }
    return 1
}"""
        code = self.run_c(src, "int main(void){return fn_run(7)!=7 || fn_run(9)!=1;}")
        self.assertNotIn('"range int[', code)

    def test_reference_invariance(self):
        with self.assertRaises(Error):
            Compiler("""fn change(n: &mut usize) {}
fn run() {
    var x: int[0..7] = 3
    change(&mut x)
}""").build(True)
