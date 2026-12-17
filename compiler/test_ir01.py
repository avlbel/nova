"""Regression cases for structured IR proofs and conservative invalidation."""

import json
import unittest
from pathlib import Path

from ir01 import optimize
from nova01 import Compiler, Error
from test_effects01 import trapped
from test_native01 import execute
from test_propagate01 import PROBE, SOURCE, private

ROOT = Path(__file__).parent
WORK = (ROOT / "bench01/work.nova").read_text()
VARIANTS = (ROOT / "versus_c/loops/variants.nova").read_text()


class Analysis(unittest.TestCase):
    def compare_trap(self, src, call, msg, prefix=""):
        old = Compiler(src, compact=False).build(library=True)
        c, _ = optimize(src)
        before = trapped(prefix + old, call)
        self.assertLess(before[0], 0)
        self.assertIn(msg, before[1])
        self.assertEqual(before, trapped(prefix + c.build(library=True), call))
        return c

    def test_evidence(self):
        c, g = optimize(SOURCE)
        report = g["report"]
        self.assertEqual(c.trace["report"]["index_checks_removed"], 3)
        self.assertEqual(c.trace["report"]["overflow_checks_removed"], 2)
        self.assertEqual(c.trace["report"]["storage_bits"], 8)
        self.assertIn('"overflow"', c.done["report"])
        self.assertIn('"overflow"', c.done["slot"])
        self.assertNotIn('"overflow"', c.done["encode"])
        first = next(v for v in report.ops if v.op == "index")
        self.assertTrue(first.proof)
        self.assertEqual(
            [v.tag for v in report.ops if v.guard == first.guard], ["", "+"]
        )
        self.assertEqual(report.dump(), optimize(SOURCE)[1]["report"].dump())
        json.dumps(report.dump())
        probe = PROBE.replace("CHANNELS", "65").replace("LENGTH", "194")
        execute(c.build(library=True), probe)
        slow, _ = optimize(SOURCE, budget=0)
        self.assertIsNone(slow.trace["report"]["storage_bits"])
        self.assertIn("index_of(", slow.done["report"])

    def test_lifetime_and_effects(self):
        src = """fn spin(n: usize) -> usize {
    while n > 0 { continue }
    return n
}
fn shrink(a: &mut Array<usize>) { a.truncate(0) }
fn run(n: usize) -> usize {
    var a = Array<usize>()
    if n > 0 {
        let view = &a
        let k = view.len
    } else {
        let view = &a
        let k = view.len
    }
    shrink(&mut a)
    return spin(n) / n
}
"""
        _, g = optimize(src)
        ir = g["run"]
        x, y = [v for v in ir.ops if v.tag == "view" and v.op == "let"]
        self.assertNotEqual(x.id, y.id)
        self.assertNotEqual(x.scope, y.scope)
        self.assertEqual(x.origins, y.origins)
        self.assertTrue(ir.lifetimes[x.origins[0]]["owner"])
        shrink, spin = [v for v in ir.ops if v.op == "call"]
        self.assertTrue(shrink.writes)
        self.assertTrue(spin.may_diverge)
        self.assertTrue(next(v for v in ir.ops if v.tag == "/").risks)
        with self.assertRaises(Error):
            optimize(src.replace("spin(n)", "unknown(n)"))

    def test_mutation_and_short_circuit(self):
        wrapper = """
fn run() -> usize {
    var a = Array<usize>()
    a.push(11)
    return f(&mut a)
}"""
        for body in [
            "if i < a.len { i = 1\n return a[i] }",
            "if i < a.len { a.truncate(0)\n return a[i] }",
            "if i < a.len { if a.len > 0 { i = 1 }\n return a[i] }",
            "let n = a.len\n a.truncate(0)\n if i < n { return a[i] }",
            "if i < a.len { while i < 2 { let item = a[i]\n i = i + 1 } }",
            "if i < a.len { if i == 0 { i = 1 } }\n return a[i]",
            "if a.len >= 1 { a.remove(0)\n return a[0] }",
        ]:
            with self.subTest(body=body):
                src = (
                    "fn f(a: &mut Array<usize>) -> usize {\n var i: usize = 0\n"
                    + body
                    + "\n return 0\n}"
                )
                src = src.replace("return a[i]\n return 0", "return a[i]")
                c = self.compare_trap(src + wrapper, "fn_run()", b"index out of range")
                self.assertIn("index_of(", c.done["f"])

    def test_call_during_guard(self):
        src = """fn shrink(a: &mut Array<usize>) -> bool {
    a.truncate(0)
    return true
}
fn f() -> usize {
    var a = Array<usize>()
    a.push(2)
    let i: usize = 0
    if i < a.len && shrink(&mut a) { return a[i] }
    return 0
}
"""
        c = self.compare_trap(src, "fn_f()", b"index out of range")
        self.assertIn("index_of(", c.done["f"])
        self.assertIsNone(c.trace["f"]["storage_bits"])

    def test_guard_does_not_cover_larger_steps(self):
        src = """fn f(i: usize, n: usize) -> usize {
    if i < n { return i + 2 }
    return 0
}"""
        self.compare_trap(src, "fn_f(SIZE_MAX-1,SIZE_MAX)", b"overflow")
        src = src.replace("return i + 2", "var j: usize = i\n j = n\n return j + 1")
        self.compare_trap(src, "fn_f(1,SIZE_MAX)", b"overflow")

    def test_normalize(self):
        simple, _ = optimize(VARIANTS, normalize=False)
        c, _ = optimize(VARIANTS)
        self.assertEqual(
            sum(f["index_checks_removed"] for f in simple.trace.values()), 0
        )
        self.assertEqual(sum(f["index_checks_removed"] for f in c.trace.values()), 7)
        self.assertIn("index_of(", c.done["keep"])
        driver = """
int main(void){
    int32_t x[257], y[257];
    Array_0_i32 xs={.data=x},ys={.data=y};
    size_t first=257,count=0;
    int32_t peak=0;
    for(size_t n=0;n<=257;n++) {
        xs.len=ys.len=n;
        if(fn_first(&xs)!=(first<n?first:n) || fn_peak(&xs)!=peak ||
           fn_count(&xs)!=count || fn_keep(&xs,&ys)!=count) abort();
        size_t k=0;
        for(size_t j=0;j<n;j++) if(x[j]>=0 && y[k++]!=x[j]) abort();
        if(fn_shift(&xs,&ys)!=n) abort();
        for(size_t j=0;j<n;j++) if(y[j]!=x[j]+7) abort();
        if(n==257) break;
        x[n]=(int32_t)(n*19%57)-21;
        if(x[n]==17 && first==257) first=n;
        count+=x[n]>=0;
        if(x[n]>peak) peak=x[n];
    }
    return 0;
}
"""
        execute(c.build(library=True), driver)

    def test_private_storage(self):
        c, _ = optimize(WORK)
        for k in ("pair", "compact", "scan"):
            self.assertEqual(c.trace[k]["storage_bits"], 8)
        self.assertEqual(len(c.trace["pair"]["local"]), 2)
        self.assertIsNone(c.trace["scratch"]["storage_bits"])
        driver = """
int main(void){
    for(size_t n=0;n<512;n++){
        size_t seed=n*877, a=0,b=0,c=0;
        for(size_t i=0;i<n;i++){
            size_t v=(i+seed)%251;
            a+=v;
            if(v%2==0)b+=v;
            c+=v*((n-1-i+seed)%127);
        }
        if(fn_scan(n,seed)!=a || fn_compact(n,seed)!=b || fn_pair(n,seed)!=c) abort();
    }
    return 0;
}
"""
        execute(c.build(library=True), driver)
        self.compare_trap(
            WORK, "fn_pair(3,0)", b"stack capacity", "#define NOVA_CAP 2\n"
        )
        self.compare_trap(WORK, "fn_compact(2,SIZE_MAX)", b"overflow")

    def test_unbounded_and_escaping(self):
        for src in (
            private("n%255", "tmp[0]=n"),
            private("n%255", "let p = &tmp[0]"),
            private("n%255", "let alias = &tmp"),
            private("n%255", "var b = Array<usize>()\n b.push(n)"),
        ):
            c, _ = optimize(src)
            self.assertIsNone(c.trace["sample"]["storage_bits"])
        c, _ = optimize(private("n%255", "tmp[0] = 256"))
        self.assertEqual(c.trace["sample"]["storage_bits"], 16)
        execute(c.build(library=True), "int main(void){return fn_sample(100)!=256;}")

    def test_nested_frame(self):
        src = """fn f(n: usize) -> usize {
    var a = Array<usize>()
    a.push(n % 4)
    if n > 0 {
        var b = Array<usize>()
        b.push(n % 8)
        return b[0]
    }
    return 0
}"""
        c = self.compare_trap(
            src,
            "fn_f(1)",
            b"stack capacity",
            "#define NOVA_CAP 1\n#define NOVA_STATIC_STACKS\n",
        )
        self.assertEqual(c.narrow[8], 1)
        execute(c.build(library=True), "int main(void){return fn_f(15)!=7;}")
