"""Checked IR loop fusion preserves independent results, frames and diagnostics."""

import unittest

from ir01 import optimize
from nova01 import Compiler
from test_effects01 import trapped
from test_native01 import execute
from test_propagate01 import PROBE, SOURCE, report_call
from versus_c.ir_fusion.cases import cases, rejected


def probe(name):
    driver = PROBE.replace("CHANNELS", "65").replace("LENGTH", "194")
    if name == "no_table":
        driver = driver.replace("weights[3*(input[n]%65)+1]", "3*(input[n]%65)+1")
    if name == "seed":
        driver = driver.replace("expected=0", "expected=7")
    if name == "final_counters":
        driver = driver.replace("!=expected", "!=expected+2*n")
    return driver


class Fusion(unittest.TestCase):
    def test_variants(self):
        for name, src in cases():
            with self.subTest(name=name):
                c, _ = optimize(src, fuse_lookup=True)
                self.assertTrue(c.trace["report"]["fused"])
                fast, slow = c.done["report"].split("} else {", 1)
                self.assertEqual(fast.count("for(;;)"), 1)
                self.assertNotIn("v_ids.data", fast)
                self.assertEqual(slow.count("for(;;)"), 2)
                self.assertIn("v_ids.data", slow)
                execute(c.build(library=True), probe(name))

    def test_rejections(self):
        for name, src in rejected():
            with self.subTest(name=name):
                c, _ = optimize(src, fuse_lookup=True)
                self.assertFalse(c.trace["report"]["fused"])
        for flags in (
            {},
            {"fuse_lookup": True, "eliminate": False},
            {"fuse_lookup": True, "budget": 0},
        ):
            self.assertFalse(optimize(SOURCE, **flags)[0].trace["report"]["fused"])

    def test_no_buffer_writes(self):
        for enabled in (False, True):
            c, _ = optimize(SOURCE, fuse_lookup=enabled)
            driver = """
int main(void) {
    size_t input[]={0,64,SIZE_MAX}, weights[194]={0};
    Array_0_usize xs={.len=3,.data=input}, table={.len=194,.data=weights};
    NStack *lane=at_Narrow8_usize(0,"probe");
    uint8_t *p=lane->data;
    memset(p,255,3);
    fn_report(&xs,&table);
    if(lane->depth || lane->top) abort();
    for(size_t i=0;i<3;i++)
        if(p[i]!=(FUSED ? 255 : 3*(input[i]%65)+1)) abort();
    return 0;
}
"""
            execute(
                "#define NOVA_CAP 3\n" + c.build(library=True),
                driver.replace("FUSED", str(int(enabled))),
            )

    def test_nested_capacity_and_error_order(self):
        src = dict(cases())["commuted_sum"].replace(
            "if weights.len",
            "var outer = Array<usize>()\n    outer.push(0)\n    if weights.len",
        )
        call = report_call(3, 194, weight="SIZE_MAX")
        for pack in (True, False):
            c, _ = optimize(src, fuse_lookup=True, pack=pack)
            self.assertTrue(c.trace["report"]["fused"])
            self.assertIn("v_outer.frame.stack", c.done["report"])
            for cap, msg in [(3, b"stack capacity"), (4, b"overflow")]:
                with self.subTest(pack=pack, cap=cap):
                    prefix = f"#define NOVA_STATIC_STACKS\n#define NOVA_CAP {cap}\n"
                    old = trapped(prefix + Compiler(src).build(library=True), call)
                    self.assertLess(old[0], 0)
                    self.assertIn(msg, old[1])
                    self.assertEqual(old, trapped(prefix + c.build(library=True), call))

    def test_scalar_width(self):
        src = dict(cases())["inline"].replace("% 65", "% 4096").replace("194", "12287")
        c, _ = optimize(src, fuse_lookup=True)
        self.assertTrue(c.trace["report"]["fused"])
        self.assertEqual(c.trace["report"]["storage_bits"], 16)
        execute(
            c.build(library=True),
            PROBE.replace("CHANNELS", "4096").replace("LENGTH", "12287"),
        )
