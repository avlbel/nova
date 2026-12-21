import unittest

from versus_c.llvm01 import borrow, accumulate
from versus_c.llvm01.loops import TOP


def sample(term="a[i] % 256", seed=0, step="i=i+1", prefix="", body="", end="n"):
    return f"""fn f(a:&Array<usize>)->usize{{
    let n=a.len
    var i:usize=0
    var s:usize={seed}
    {prefix}
    while i < {end} {{
        {body}
        s=s+{term}
        {step}
    }}
    return s
}}"""


class SumTests(unittest.TestCase):
    def test_limit(self):
        for end in ("n", "a.len"):
            ir = accumulate.lower(sample(seed=TOP - 510, end=end))
            self.assertIn("icmp ule i64", ir)
            self.assertIn(", 2\n", ir)
            self.assertEqual(ir.count("add nuw i64"), 1)
            self.assertEqual(ir.count("call {i64, i1} @llvm.uadd"), 3)
            self.assertEqual(ir.count("icmp uge i64"), 2)

    def test_no_branch(self):
        for term in ("1", "0", "a[i] % 1"):
            ir = accumulate.lower(sample(term))
            self.assertIn("add nuw i64", ir)
            self.assertNotIn("icmp ule i64", ir)

    def test_reject(self):
        for code in (
            sample("a[i]"),
            sample("a[i] % 0"),
            sample("a[i] % n"),
            sample(body="if i==0 { continue }"),
            sample(step="if i>0 { i=i+1 }"),
            sample(body="loop { break }"),
            sample(prefix="i=1"),
            sample(body="if i>0 { s=0 }"),
            sample(step="i=i+2"),
            sample(prefix="s=1"),
            sample(end="n+1"),
            sample("g(i)%2") + "\nfn g(x:usize)->usize{return x}",
        ):
            with self.subTest(code=code):
                self.assertEqual(
                    accumulate.lower(code), borrow.lower(code, library=True)
                )

    def test_nested_add_and_predicate(self):
        code = sample("(a[i]+1)%17").replace(
            "s=s+(a[i]+1)%17", "if a[i]%11==0 { s=s+(a[i]+1)%17 }"
        )
        ir = accumulate.lower(code, multiple=True)
        self.assertIn("mul i64", ir)
        self.assertEqual(ir.count("add nuw i64"), 1)
        self.assertEqual(ir.count("call {i64, i1} @llvm.uadd"), 5)

    def test_single_loop(self):
        for code in (sample(), sample(seed=TOP - 1, term="1"), sample("a[i]")):
            self.assertEqual(accumulate.single(code), borrow.lower(code, library=True))
        self.assertIn("add nuw i64", accumulate.single(sample("1")))
        self.assertNotIn("icmp ule i64", accumulate.single(sample("1")))
