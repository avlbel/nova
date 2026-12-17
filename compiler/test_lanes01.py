"""Static root assignment versus ordinary first-free selection."""

import os
import subprocess as sp
import sys
import tempfile
import unittest
from pathlib import Path

from nova01 import Compiler, Error
from versus_c.lanes.kernels import CASES, nova

SCOPES = """fn leaf(x: i32) -> i32 {
    var a = Array<i32>()
    a.push(x)
    return a[0]
}
fn main() -> i32 {
    var outer = Array<i32>()
    outer.push(9)
    var i = 0
    var total = 0
    loop {
        var b = Array<i32>()
        b.push(i)
        outer.push(i)
        i = i + 1
        if i == 2 { continue }
        if i == 6 { break }
        if i < 4 {
            var c = Array<i32>()
            c.push(b[0])
            total = total + leaf(c[0])
        } else {
            var d = Array<i32>()
            d.push(b[0])
            total = total + leaf(d[0])
        }
    }
    return total + outer[0]
}
"""

MIXED = """fn make(x: i32) -> Array<i32> {
    var a = Array<i32>()
    a.push(x)
    return a
}
fn main() -> i32 {
    let a = make(9)
    let b = make(11)
    var c = Array<i32>()
    c.push(a[0]+b[0])
    return c[0]
}
"""

PROBE = r"""
#include <assert.h>
#ifdef TEST_FAIL
static int calls;
void *__real_mmap(void *,size_t,int,int,int,off_t);
void *__wrap_mmap(void *p,size_t n,int prot,int flags,int fd,off_t off) {
    if (++calls==TEST_FAIL) return MAP_FAILED;
    return __real_mmap(p,n,prot,flags,fd,off);
}
#endif
int main(void) {
    for(int r=0;r<40;++r) {
        int32_t answer=fn_main();
        printf("%d\n",answer);
        for(size_t j=0;j<sizeof(lanes_Array_0_i32)/sizeof(NStack);++j)
            assert(!lanes_Array_0_i32[j].depth && !lanes_Array_0_i32[j].top);
    }
}
"""


def run(text, planned, cap=16, static=False, fail=0, fuse=False):
    c = Compiler(
        text,
        opt_ranges=True,
        static_lanes=planned,
        loop_ir="auto" if fuse else None,
        fuse_loops=fuse,
        elide_frames=fuse,
    )
    code = c.build()
    # Check every statically selected lane against first-free at its use.
    signature = "static inline NStack *at_Array_0_i32(size_t i, const char *site) {"
    assert code.count(signature) == 1
    code = code.replace(
        signature,
        signature
        + """
    size_t first=0;
    while(first<sizeof(lanes_Array_0_i32)/sizeof(NStack) && lanes_Array_0_i32[first].depth) ++first;
    if(i!=first || lanes_Array_0_i32[i].top) abort();
"""
        if not fuse
        else signature,
    )
    code = code.replace("int main(void){return fn_main();}", PROBE)
    flags = [
        "-std=c11",
        "-O2",
        "-march=native",
        "-pedantic-errors",
        f"-DNOVA_CAP={cap}",
    ]
    if static:
        flags += ["-DNOVA_STATIC_STACKS"]
    if fail:
        flags += [f"-DTEST_FAIL={fail}", "-Wl,--wrap=mmap"]
    if os.getenv("LANE_SANITIZE"):
        flags += [
            "-fsanitize=address,undefined",
            "-fno-sanitize-recover=all",
            "-no-pie",
        ]
    with tempfile.TemporaryDirectory() as d:
        app = Path(d) / "app"
        sp.run(
            ["cc", *flags, "-x", "c", "-", "-o", app], text=True, input=code, check=True
        )
        return c, sp.run([app], capture_output=True, check=False, text=True, timeout=10)


class Lanes(unittest.TestCase):
    def compare(self, text, value, **opts):
        for planned in (False, True):
            c, r = run(text, planned, **opts)
            self.assertEqual(
                (r.returncode, r.stdout, r.stderr), (0, (str(value) + "\n") * 40, "")
            )
        return c.info

    def trap(self, text, reason, **opts):
        for planned in (False, True):
            _, r = run(text, planned, **opts)
            self.assertLess(r.returncode, 0)
            self.assertEqual(r.stderr, reason + "\n")

    def test_scopes_and_unwind(self):
        info = self.compare(SCOPES, 18)
        plan = info["main"]["static_lanes"]
        # Reading b after opening c or d keeps them in a separate lane.
        self.assertEqual(plan["peak"], 4)
        self.assertEqual(info["leaf"]["placement"][0]["lane"], 3)
        roots = info["main"]["placement"]
        self.assertEqual([x.get("lane") for x in roots], [0, 1, 2, 2])
        # Copying the scalar first lets the child borrow b's stack.
        frozen = SCOPES.replace(
            "        if i < 4", "        let item = b[0]\n        if i < 4"
        ).replace(".push(b[0])", ".push(item)")
        info = self.compare(frozen, 18)
        self.assertEqual(info["main"]["static_lanes"]["peak"], 3)
        self.assertEqual(info["leaf"]["placement"][0]["lane"], 2)
        roots = info["main"]["placement"]
        self.assertEqual([x.get("lane") for x in roots], [0, 1, None, None])
        self.assertEqual(roots[-1]["above"], "b")

    def test_mixed_depth(self):
        info = self.compare(MIXED, 20, static=True)
        self.assertEqual(info["make"]["entry_depth"], [0, 1])
        self.assertNotIn("lane", info["make"]["placement"][0])
        self.assertEqual(info["main"]["placement"][0]["lane"], 2)

    def test_programs(self):
        for case, k in CASES.items():
            with self.subTest(case=case):
                expected = k * 5 + k * (k + 1) // 2
                if case == "branches":
                    expected = k * 5 * 8
                if case == "nested":
                    expected *= 8
                info = self.compare(nova(case), expected, static=True)
                self.assertEqual(
                    info["main"]["static_lanes"]["peak"], k + 1 + (case == "nested")
                )

    def test_fusion(self):
        source = (
            (Path(__file__).parent / "versus_c/chains/work.nova").read_text()
            + """
fn main() -> i32 {
    var x = Array<i32>()
    x.push(3)
    let y = split(&x)
    let z = compact(&x)
    return y + z
}
"""
        )
        info = self.compare(source, 48, fuse=True)
        self.assertEqual(info["main"]["static_lanes"]["peak"], 7)

    def test_fallbacks(self):
        move = """fn consume(x: Array<i32>) -> i32 {return x[0]}
fn main() -> i32 {
    var x = Array<i32>()
    x.push(17)
    return consume(x)
}"""
        self.assertIn("fallback", self.compare(move, 17)["main"]["static_lanes"])
        c = Compiler(MIXED, static_lanes=True)
        a = c.build()
        self.assertIn("at_Array_0_i32(2,", a)
        self.assertIn(
            "fallback",
            self.compare(
                """fn main() -> i32 {
    var a = Array<i32>()
    a.push(9)
    let moved = a
    return moved[0]
}""",
                9,
            )["main"]["static_lanes"],
        )
        self.assertEqual(c.build(True), Compiler(MIXED).build(True))
        self.assertNotIn("static_lanes", c.info["main"])
        self.assertEqual(c.build(), a)
        with self.assertRaises(Error):
            Compiler("fn main() -> i32 {return main()}", static_lanes=True).build()

    def test_capacity(self):
        self.trap(SCOPES, "14:9: Nova trap: stack capacity", cap=1)

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux mmap backing")
    def test_fault_order(self):
        for j, site in enumerate(["2:5", "2:5", "9:5"], 1):
            self.trap(MIXED, site + ": Nova trap: stack reservation failed", fail=j)
