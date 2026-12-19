"""Isolated bit experiment. Stable compilation must be untouched."""
import unittest
from nova01 import Compiler, Error
from test_effects01 import trapped
from test_native01 import execute
from versus_c.bits.words import WordCompiler, OPS


class Words(unittest.TestCase):
    def test_isolation_and_priority(self):
        src = "fn size(x: usize) -> usize { return popcount(x) }"
        with self.assertRaisesRegex(Error, "E_UNKNOWN"):
            Compiler(src).build(True)
        user = src + "\nfn popcount(x: usize) -> usize { return x }"
        self.assertEqual(Compiler(user).build(True), WordCompiler(user).build(True))
        wrong = src + "\nfn popcount(x: bool) -> usize { return 7 }"
        with self.assertRaisesRegex(Error, "expected bool"):
            WordCompiler(wrong).build(True)
        with self.assertRaises(ValueError):
            WordCompiler(src, mode="sse")

    def test_composition(self):
        src = """fn sample(x: usize) -> usize {
    let v = rotate_right(rotate_left(x, 17), 17)
    return 2 + popcount(v)
}
"""
        c = WordCompiler(src)
        code = c.build(True)
        self.assertEqual(c.build(True), code)
        self.assertEqual(set(c.info), {"sample", "rotate_left", "rotate_right", "popcount"})
        self.assertNotIn("fn_leading_zeros", code)
        self.assertEqual(c.info["sample"]["reads"], ["x"])
        self.assertEqual(c.info["sample"]["writes"], [])
        self.assertFalse(c.info["popcount"]["may_trap"])
        self.assertEqual(c.info["popcount"]["intrinsic"]["range"], [0, 64])
        execute(code, """int main(void) {
            if (fn_sample(0) != 2 || fn_sample(5) != 4) abort();
            if (fn_sample(SIZE_MAX) != 2 + sizeof(size_t)*8) abort();
            return 0;
        }""")

    def test_types(self):
        for expr, msg in (("popcount(true)", "expected usize"),
                          ("rotate_left(1)", "argument count"),
                          ("trailing_zeros(1,2)", "argument count"),
                          ("rotate_right(0,-1)", "expected usize"),
                          ("leading_zeros(18446744073709551616)", "out of range"),
                          ("popcount_other(7)", "E_UNKNOWN")):
            with self.subTest(expr=expr), self.assertRaisesRegex(Error, msg):
                WordCompiler("fn bad() -> usize { return "+expr+" }").build(True)
        with self.assertRaisesRegex(Error, "expected i32"):
            WordCompiler("fn bad() -> i32 { return popcount(7) }").build(True)

    def test_edges(self):
        src = "\n".join(f"fn check_{name}(x: usize, n: usize) -> usize "
                        + "{ return " + name + ("(x,n)" if arity == 2 else "(x)") + " }"
                        for name, arity in OPS.items())
        driver = """
        int main(void) {
            size_t w = 8*sizeof(size_t), top = SIZE_MAX/2+1;
            if (fn_check_popcount(SIZE_MAX,0)!=w || fn_check_popcount(0,0)) abort();
            if (fn_check_leading_zeros(0,0)!=w || fn_check_trailing_zeros(0,0)!=w) abort();
            for(size_t i=0; i<w; i++) {
                size_t bit = (size_t)1 << i;
                if (fn_check_leading_zeros(bit,0)!=w-i-1 || fn_check_trailing_zeros(bit,0)!=i) abort();
                if (fn_check_rotate_left(1,i)!=bit || fn_check_rotate_right(bit,i)!=1) abort();
                if (fn_check_rotate_right(bit,w)!=bit || fn_check_rotate_left(bit,2*w)!=bit) abort();
            }
            if (fn_check_rotate_left(1,SIZE_MAX)!=top || fn_check_rotate_right(top,SIZE_MAX)!=1) abort();
            return 0;
        }"""
        for mode in ("portable", "auto", "swar"):
            c = WordCompiler(src, mode)
            execute(c.build(True), driver)
            for name in OPS:
                row = c.info["check_"+name]
                self.assertFalse(row["may_trap"] or row["unknown_effects"] or row["writes"])

    def test_evaluation(self):
        src = """fn turn(a: usize, b: usize) -> usize {
    return rotate_right(1 / a, 2 / b)
}
fn skip(x: usize) -> bool {
    return x == 0 || popcount(1 / x) == 1
}
"""
        c = WordCompiler(src)
        code = c.build(True)
        self.assertTrue(c.info["turn"]["may_trap"])
        self.assertEqual(c.info["turn"]["reads"], ["a", "b"])
        execute(code, "int main(void){ if(!fn_skip(0))abort(); return 0; }")
        for a, site in ((0, "2:25"), (1, "2:32")):
            rc, err = trapped(code, f"fn_turn({a}, 0)")
            self.assertEqual(rc, -6)
            self.assertEqual(err, (site+": Nova trap: zero divisor\n").encode())

    def test_range(self):
        src = "fn f(x: usize) -> int[0..1] { return popcount(x) }"
        c = WordCompiler(src)
        code = c.build(True)
        self.assertTrue(c.info["f"]["may_trap"])
        execute(code, "int main(void){ if(fn_f(4)!=1)abort();return 0; }")
        rc, err = trapped(code, "fn_f(7)")
        self.assertEqual(rc, -6)
        self.assertIn(b"Nova trap:", err)

    def test_once_left_to_right(self):
        src = """struct Box { x: usize }
fn take(b: &mut Box) -> usize {
    b.x = b.x + 1
    return b.x
}
fn probe() -> usize {
    var b = Box { x: 1 }
    let y = rotate_left(take(&mut b), take(&mut b))
    return y + b.x
}
"""
        c = WordCompiler(src)
        # 2 rotated by 3 plus 3. Reversing evaluation would return 15.
        execute(c.build(True), "int main(void){ if(fn_probe()!=19)abort();return 0; }")
        self.assertTrue(c.info["probe"]["may_trap"])

    def test_schedule(self):
        from collections import Counter
        from versus_c.bits.data import plan
        counts = Counter(tuple(r[k] for k in ("op", "a", "b", "shape", "flip"))
                         for r in plan())
        self.assertEqual(len(counts), 270)
        self.assertEqual(set(counts.values()), {20})

    def test_bad_kernels(self):
        from pathlib import Path
        import subprocess as sp
        import tempfile
        from versus_c.bits.build import HERE
        from versus_c.bits.data import files
        src = """#include <stddef.h>
void map_popcount(size_t n, size_t *a, size_t *k, size_t *out) {
    for (size_t i = 0; i < n; ++i) out[i] = 1;
    MUTATION
}
"""
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            list(files("tiny", [1,2], [4,5], d))
            raw = (d/"tiny_popcount").read_bytes()
            for mutation in ("", "out[1]=0;", "a[1]++;", "k[0]=0;", "out[n]++;", "a[-1]++;",
                             "static int once; if (once++) out[0]=4;"):
                with self.subTest(mutation=mutation):
                    sp.run(["cc", "-DPLAIN", HERE/"driver.c", "-x", "c", "-", "-o", d/"app"],
                           input=src.replace("MUTATION", mutation), text=True, check=True)
                    p = sp.run([d/"app", "0", "2", "1"], input=raw, cwd=d, capture_output=True)
                    self.assertEqual(p.returncode, -6 if mutation else 0)

    def test_comparison_plans(self):
        from versus_c.bits import fallback, layout, order
        from versus_c.bits.data import plan
        from versus_c.bits.build import HERE
        from versus_c.calls.measure import read
        self.assertEqual(len(list(plan(fallback.pairs(), 40, fallback.SEED))), 14400)
        self.assertEqual(len(list(order.schedule())), 2880)
        builds = read(HERE/"layout/builds.csv")
        self.assertEqual(len(layout.pairs(builds)), 14)
        for key in ("addr", "body", "kernel"):
            with self.assertRaises((AssertionError, ValueError)):
                layout.pairs([dict(builds[0], **{key:"1"}), *builds[1:]])

    def test_model(self):
        from versus_c.bits.check import expected
        self.assertEqual(expected(0, 0, 32), (0, 32, 32, 0, 0))
        self.assertEqual(expected(1, 64, 64), (1, 63, 0, 1, 1))
        self.assertEqual(expected(1, 31, 32), (1, 31, 0, 1<<31, 2))
        self.assertEqual(expected(1<<63, 1, 64), (1, 0, 63, 1, 1<<62))
