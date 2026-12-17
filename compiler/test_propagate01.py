"""Interprocedural facts, private representations and trap ordering."""

import unittest
from pathlib import Path

from intervals01 import FULL
from nova01 import Compiler, Error
from propagate01 import optimize
from test_effects01 import trapped
from test_native01 import execute

HERE = Path(__file__).parent / "versus_c/propagate"
SOURCE = (HERE / "work.nova").read_text()
PROBE = """
int main(void) {
    size_t input[1024], weights[LENGTH];
    for(size_t k=0;k<LENGTH;k++) weights[k]=(k*331+1)%997;
    Array_0_usize xs={.len=0,.data=input}, table={.len=LENGTH,.data=weights};
    size_t expected=0;
    for(size_t n=0;n<1024;n++) {
        xs.len=n;
        if(fn_report(&xs,&table)!=expected) abort();
        table.len=LENGTH-1;
        if(fn_report(&xs,&table)!=0) abort();
        table.len=LENGTH;
        input[n]=(n==0 ? SIZE_MAX : n*UINT64_C(12252212737));
        expected+=weights[3*(input[n]%CHANNELS)+1];
    }
    return 0;
}
"""


def private(expr, other=""):
    return f"""fn sample(n: usize) -> usize {{
    var tmp = Array<usize>()
    tmp.push({expr})
    {other}
    return tmp[tmp.len - 1]
}}
"""


def expect_trap(test, source, call, cause, defines=""):
    normal = Compiler(source).build(library=True)
    opt, trace = optimize(source, fuse_lookup=True)
    before = trapped(defines + normal, call)
    test.assertLess(before[0], 0)
    test.assertIn(cause, before[1])
    test.assertEqual(before, trapped(defines + opt.build(library=True), call))
    return trace["functions"]


def report_call(n, m, events="64,64,64", weight="1"):
    return f"""size_t x[3]={{{events}}}, t[194]={{0}};
    t[193]={weight};
    Array_0_usize xs={{.len={n},.data=x}}, table={{.len={m},.data=t}};
    fn_report(&xs,&table)"""


class Propagation(unittest.TestCase):
    def test_context_and_budget(self):
        c, trace = optimize(SOURCE)
        funcs = trace["functions"]
        self.assertEqual(funcs["slot"]["result"], FULL)
        self.assertEqual(funcs["encode"]["result"], (1, 193))
        self.assertEqual(funcs["encode"]["calls"][1]["arguments"], [(0, 64)])
        self.assertIn('"overflow"', c.done["slot"])
        self.assertNotIn('"overflow"', c.done["encode"])
        self.assertEqual(funcs["report"]["index_checks_removed"], 1)
        self.assertEqual(funcs["report"]["storage_bits"], 8)
        self.assertFalse(funcs["report"]["fused"])
        _, limited = optimize(SOURCE, budget=0, fuse_lookup=True)
        self.assertGreater(limited["fallbacks"], 0)
        self.assertIsNone(limited["functions"]["report"]["storage_bits"])
        self.assertFalse(limited["functions"]["report"]["fused"])
        expect_trap(self, SOURCE, "fn_slot(SIZE_MAX)", b"overflow")

    def test_joins_and_unknown_writes(self):
        src = """fn cap(n: usize) -> usize {
    if n < 128 { return n }
    return 250
}
""" + private("cap(n)", "if n > 10 { tmp.push(256) }")
        c, t = optimize(src)
        self.assertEqual(t["functions"]["cap"]["result"], (0, 250))
        self.assertEqual(t["functions"]["sample"]["storage_bits"], 16)
        execute(
            c.build(library=True),
            "int main(void){return fn_sample(9)!=9 || fn_sample(999)!=256;}",
        )
        _, t = optimize(src.replace("tmp.push(256)", "tmp.push(n)"))
        self.assertIsNone(t["functions"]["sample"]["storage_bits"])

    def test_width_edges(self):
        for high, bits in [
            (255, 8),
            (256, 16),
            (65535, 16),
            (65536, 32),
            (2**32 - 1, 32),
            (2**32, None),
        ]:
            with self.subTest(high=high):
                c, t = optimize(private(f"n % {high + 1}"))
                self.assertEqual(t["functions"]["sample"]["storage_bits"], bits)
                execute(
                    c.build(library=True),
                    f"int main(void){{return fn_sample({high}ULL)!={high}ULL;}}",
                )

    def test_escapes(self):
        for src in (
            private("n % 8", "tmp[0] = n"),
            private("n % 8", "let xs = &tmp"),
            private("n % 8", "tmp.truncate(1)"),
            private("n % 8", "var extra = Array<usize>()"),
            private("n % 8")
            .replace("-> usize", "-> Array<usize>")
            .replace("return tmp[tmp.len - 1]", "return tmp"),
            "fn update(v: &mut usize) {}\n" + private("n % 8", "update(&mut tmp[0])"),
        ):
            with self.subTest(src=src):
                _, trace = optimize(src)
                self.assertIsNone(trace["functions"]["sample"]["storage_bits"])

    def test_alias_and_mutable_facts(self):
        src = """fn sample(n: usize) -> usize {
    var tmp = Array<usize>()
    var x: usize = n % 17
    if n > 5 { x = n }
    tmp.push(x)
    return tmp[0]
}
"""
        c, t = optimize(src)
        self.assertIsNone(t["functions"]["sample"]["storage_bits"])
        execute(
            c.build(library=True),
            "int main(void){return fn_sample(SIZE_MAX)!=SIZE_MAX;}",
        )
        src = SOURCE.replace("weights: &Array", "weights: &mut Array")
        _, t = optimize(src, fuse_lookup=True)
        self.assertEqual(t["functions"]["report"]["index_checks_removed"], 0)
        self.assertFalse(t["functions"]["report"]["fused"])

    def test_counted_helper_and_nested_calls(self):
        count = (
            (HERE.parent / "effects/flags/work.nova")
            .read_text()
            .split("fn describe")[0]
        )
        src = count + SOURCE.replace("code % 65", "count(code)")
        c, t = optimize(src, fuse_lookup=True)
        self.assertEqual(t["functions"]["channel"]["result"], (0, 64))
        self.assertTrue(t["functions"]["report"]["fused"])
        execute(
            c.build(library=True),
            """int main(void) {
            size_t x[]={0,1,SIZE_MAX}, y[194]={0};
            y[1]=7; y[4]=14; y[193]=21;
            Array_0_usize xs={.data=x,.len=3}, ys={.data=y,.len=194};
            return fn_report(&xs,&ys)!=42;
        }""",
        )

    def test_differential(self):
        for n in (65, 4096):
            size = 3 * n - 1
            src = SOURCE.replace("% 65", f"% {n}").replace("194", str(size))
            probe = PROBE.replace("CHANNELS", str(n)).replace("LENGTH", str(size))
            for pack, eliminate, fuse in [
                (True, False, False),
                (False, True, False),
                (True, True, False),
                (True, True, True),
            ]:
                with self.subTest(n=n, pack=pack, eliminate=eliminate, fuse=fuse):
                    c, t = optimize(
                        src, pack=pack, eliminate=eliminate, fuse_lookup=fuse
                    )
                    self.assertEqual(t["functions"]["report"]["fused"], fuse)
                    execute(c.build(library=True), probe)

    def test_capacity_and_error_order(self):
        call = report_call(3, 194, weight="SIZE_MAX")
        for config in (
            "#define NOVA_CAP 2\n",
            "#define NOVA_STACK_BYTES 16\n#define NOVA_STATIC_STACKS\n",
        ):
            t = expect_trap(self, SOURCE, call, b"stack capacity", config)
            self.assertTrue(t["report"]["fused"])
        expect_trap(self, SOURCE, call, b"overflow", "#define NOVA_CAP 3\n")
        short = SOURCE.replace(">= 194", ">= 193")
        t = expect_trap(self, short, report_call(1, 193), b"index out of range")
        self.assertFalse(t["report"]["fused"])
        self.assertEqual(t["report"]["index_checks_removed"], 0)

    def test_bounded_result_is_not_total(self):
        # The last map fails before an earlier pair can overflow the sum.
        src = SOURCE.replace("code % 65", "64 / (code % 2)")
        t = expect_trap(
            self, src, report_call(3, 194, "1,1,0", "SIZE_MAX"), b"zero divisor"
        )
        self.assertEqual(t["channel"]["result"], (64, 64))
        self.assertEqual(t["report"]["storage_bits"], 8)
        self.assertFalse(t["report"]["fused"])
        with self.assertRaises(Error):
            optimize(SOURCE.replace("slot(channel(code))", "absent(code)"))
