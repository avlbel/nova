"""Cross-loop value forwarding on existing programs and adversarial mutations."""

import unittest
from pathlib import Path

from ir01 import optimize
from nova01 import Compiler
from test_effects01 import trapped
from test_lookup01 import probe
from test_native01 import execute
from test_propagate01 import report_call
from versus_c.ir_fusion.cases import cases, rejected

ROOT = Path(__file__).parent
WORK = (ROOT / "bench01/work.nova").read_text()
FLIGHTS = (ROOT / "versus_c/flights/staged.nova").read_text()
MULTI = (ROOT / "versus_c/stream/work.nova").read_text()
FLIGHT_CALL = """S_Flight rows[]={{24,1000},{0,1000},{0,1000}};
size_t totals[24]={0};
Array_0_Flight input={.data=rows,.len=3};
Array_0_usize buckets={.data=totals,.len=24};
fn_report(&input,&buckets)"""


class Flow(unittest.TestCase):
    def trap(self, src, call, msg, capacity):
        prefix = f"#define NOVA_CAP {capacity}\n"
        c, _ = optimize(src, stream=True)
        self.assertTrue(any(v["fused"] for v in c.trace.values()))
        expected = trapped(
            prefix + Compiler(src, compact=False).build(library=True), call
        )
        self.assertLess(expected[0], 0)
        self.assertIn(msg, expected[1])
        self.assertEqual(expected, trapped(prefix + c.build(library=True), call))

    def test_multi(self):
        for pack in (True, False):
            c, g = optimize(MULTI, stream=True, pack=pack)
            self.assertEqual(g["summary"].flow[0]["reads"], 4)
            self.assertTrue(c.trace["summary"]["fused"])
            self.assertNotIn("v_keys.data", c.done["summary"].split("} else {")[0])
            execute(
                c.build(library=True),
                """
int main(void){
    size_t input[1024], high=0,count=0,hash=0;
    Array_0_usize xs={.data=input};
    for(size_t n=0;n<1024;n++){
        xs.len=n;
        if(fn_summary(&xs)!=high+count+hash) abort();
        input[n]=n ? n*23571 : SIZE_MAX;
        size_t k=input[n]%251;
        if(k>high)high=k;
        count+=k>=100;
        hash=(hash*31+k)%1000003;
    }
    return 0;
}
""",
            )
        for flags in ({}, {"fuse_lookup": True}, {"stream": True, "eliminate": False}):
            self.assertFalse(optimize(MULTI, **flags)[0].trace["summary"]["fused"])

    def test_original_corpus(self):
        c, g = optimize(WORK, stream=True)
        self.assertEqual(
            [k for k, t in c.trace.items() if t["fused"]], ["scan", "scratch"]
        )
        self.assertEqual(g["scratch"].flow[-1]["forward"], "tmp")
        self.assertEqual(len(g["scratch"].flow[-1]["guards"]), 2)
        execute(
            c.build(library=True),
            """
int main(void){
    if(fn_scan(0,SIZE_MAX)!=0 || fn_scan(1,SIZE_MAX)!=SIZE_MAX%251)abort();
    for(size_t n=0;n<=256;n++){
        size_t seed=n*9001,s=0,t=0;
        for(size_t i=0;i<n;++i){
            s+=(i+seed)%251;
            for(size_t j=0;j<256;++j)t+=(i+j+seed)%251;
        }
        if(fn_scan(n,seed)!=s || fn_scratch(n,seed)!=t)abort();
    }
    return 0;
}
""",
        )
        for call, reason, cap in [
            ("fn_scan(3,0)", b"stack capacity", 2),
            ("fn_scan(3,SIZE_MAX)", b"overflow", 2),
            ("fn_scratch(2,SIZE_MAX-255)", b"overflow", 256),
            ("fn_scratch(1,0)", b"stack capacity", 255),
        ]:
            self.trap(WORK, call, reason, cap)

    def test_filter(self):
        c, g = optimize(FLIGHTS, stream=True)
        self.assertTrue(g["report"].flow[0]["filtered"])
        execute(
            c.build(library=True),
            """
int main(void){
    S_Flight rows[512]; size_t totals[24], expected[24]={0};
    Array_0_Flight xs={.data=rows};
    Array_0_usize groups={.data=totals,.len=24};
    for(size_t n=0;n<512;n++){
        xs.len=n;
        memset(totals,0,sizeof totals);
        fn_report(&xs,&groups);
        if(memcmp(expected,totals,sizeof totals))abort();
        rows[n]=(S_Flight){n%24,n*463%2011};
        if(rows[n].f_miles>=1000) expected[n%24]+=rows[n].f_miles;
    }
    return 0;
}
""",
        )
        self.trap(FLIGHTS, FLIGHT_CALL, b"stack capacity", 2)
        self.trap(FLIGHTS, FLIGHT_CALL, b"index out of range", 3)
        self.trap(FLIGHTS, FLIGHT_CALL.replace("24,1000", "0,SIZE_MAX"), b"overflow", 3)
        self.trap(
            FLIGHTS, FLIGHT_CALL.replace("0,1000", "0,100"), b"index out of range", 2
        )

    def test_previous_suite(self):
        for name, src in cases():
            with self.subTest(name=name):
                c, _ = optimize(src, stream=True)
                self.assertTrue(c.trace["report"]["fused"])
                execute(c.build(library=True), probe(name))
        for name, src in rejected():
            with self.subTest(name=name):
                c, _ = optimize(src, stream=True)
                self.assertEqual(
                    c.trace["report"]["fused"], name in ("short_table", "mutable_table")
                )
                if name == "short_table":
                    self.trap(src, report_call(1, 193), b"index out of range", 3)
                elif name == "mutable_table":
                    execute(c.build(library=True), probe("original"))

    def test_reject_dependencies(self):
        base = WORK.split("fn compact")[0]
        for src in [
            base.replace("while i < n", "while i < 10", 1),
            base.replace("i = 0", "i = 1"),
            base.replace("a[i]", "a[n-i-1]"),
            base.replace("return sum", "return sum+a.len"),
            base.replace("var a", "var bias: usize = 0\n var a")
            .replace("i + seed", "i + bias")
            .replace("sum = sum + a[i]", "bias = bias + a[i]"),
            base.replace("sum = sum + a[i]", "if i > 0 { break }\n sum = sum + a[i]"),
            base.replace("sum = sum + a[i]", "i = i + a[i]"),
            base.replace("sum = sum + a[i]", "a[i] = sum"),
            base.replace("i + seed", "i / seed"),
            MULTI.replace("var high", "let borrowed = &keys\n var high"),
            MULTI.replace("keys[j]", "keys[j+1]", 1),
            MULTI.replace("var high", "keys.truncate(0)\n var high"),
            MULTI.replace(
                "events: &Array<usize>",
                "events: &Array<usize>, output: &mut Array<usize>",
            ).replace("high = keys[j]", "output[j] = keys[j]"),
        ]:
            with self.subTest(src=src):
                c, g = optimize(src, stream=True)
                self.assertFalse(any(t["fused"] for t in c.trace.values()))
                self.assertTrue(any("keep" in r for ir in g.values() for r in ir.flow))

    def test_producer_error_precedes_consumer(self):
        src = (
            WORK.split("fn compact")[0]
            .replace("sum: usize = 0", "sum: usize = 1")
            .replace("sum + a[i]", "sum / a[i]")
            .replace("% 251", "% 1")
        )
        self.trap(src, "fn_scan(2,SIZE_MAX)", b"overflow", 2)
        self.trap(src, "fn_scan(2,0)", b"zero divisor", 2)
        self.trap(src, "fn_scan(2,0)", b"stack capacity", 1)
