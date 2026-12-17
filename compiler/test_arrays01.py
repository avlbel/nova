"""Private array storage, fallback order and physical lane reuse."""

import os
import subprocess as sp
import sys
import tempfile
import unittest
from pathlib import Path

from nova01 import Compiler
from versus_c.lanes.kernels import CASES, nova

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
    int32_t data[1024]={0};
    Array_0_i32 xs={.data=data};
    size_t sizes[]={SIZES};
    for(size_t t=0;t<sizeof sizes/sizeof *sizes;++t) {
        xs.len=sizes[t];
        for(size_t i=0;i<xs.len;i++) data[i]=(int32_t)t;
#ifdef OVERFLOW
        data[OVERFLOW]=INT32_MAX;
#endif
        printf("%d\n",fn_kernel(&xs));
        for(size_t i=0;i<sizeof lanes_Array_0_i32/sizeof(NStack);++i) {
            NStack *s=&lanes_Array_0_i32[i];
            assert(!s->top && !s->depth);
            if(!s->data) continue;
            void *p=s->data;
            assert(at_Array_0_i32(i,"repeat")->data==p && s->capacity==NOVA_CAP);
#ifdef OFFSET
            assert((uintptr_t)p%4096==64*(i%64));
#endif
        }
    }
}
"""


def execute(text, mode, sizes, cap=1024, static=False, fail=0, overflow=None):
    c = Compiler(text, array_layout=mode)
    code = c.build(library=True) + PROBE
    flags = ["-O2", f"-DNOVA_CAP={cap}", "-DSIZES=" + ",".join(map(str, sizes))]
    if static:
        flags.append("-DNOVA_STATIC_STACKS")
    elif mode and sys.platform == "linux":
        flags.append("-DOFFSET")
    if overflow is not None:
        flags.append(f"-DOVERFLOW={overflow}")
    if fail:
        flags += ["-Wl,--wrap=mmap", f"-DTEST_FAIL={fail}"]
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
        return sp.run([app], check=False, capture_output=True, timeout=10, text=True)


def bounded(n):
    return nova("six").replace(
        "var total", f"if xs.len > {n} {{ return 0 }}\nvar total"
    )


class Arrays(unittest.TestCase):
    def plan(self, text):
        c = Compiler(text, array_layout="auto", static_lanes=True, opt_ranges=True)
        c.build()
        return c.info["kernel"].get("array_layout")

    def test_plans(self):
        for case in CASES:
            plan = self.plan(nova(case))
            if case in ("shared", "nested"):
                self.assertIsNone(plan)
            else:
                self.assertEqual(
                    plan["roots"], CASES[case] * (2 if case == "branches" else 1)
                )
                self.assertFalse(plan["fixed"])
        self.assertEqual(
            self.plan(bounded(13)),
            {"roots": 6, "cap": 13, "fixed": True, "compact": True},
        )
        self.assertFalse(self.plan(bounded(129))["fixed"])
        with self.assertRaises(ValueError):
            Compiler(nova("one"), array_layout="bad")

    def test_decline(self):
        for source in (
            nova("one").replace("p = p + 1", "p = p + 2"),
            nova("one").replace("p = p + 1", "a0.push(x)\np = p + 1"),
            nova("one").replace("var i:", "a0.push(0)\nvar i:"),
            nova("one").replace("var i:", "a0.truncate(0)\nvar i:"),
            nova("one").replace("var i:", "let refa = &a0\nvar i:"),
            nova("one").replace("a0.push(x + 1)", "if x > 0 { a0.push(x) }"),
            nova("six").replace("a1.push", "a0.push"),
            nova("one").replace("let x = xs[p]", "let x = helper(xs[p])")
            + "\nfn helper(x: i32) -> i32 { return x }",
        ):
            self.assertIsNone(self.plan(source))

    def test_reuse(self):
        sizes = [0, 1, 13, 127, 128, 129, 1024, 0, 128, 1]
        for mode in ("offset", "hoist", "auto", "reserve"):
            for static in (True, False):
                r = execute(nova("six"), mode, sizes, static=static)
                self.assertEqual((r.returncode, r.stderr), (0, ""))
                self.assertEqual(
                    list(map(int, r.stdout.split())),
                    [n * (6 * t + 21) for t, n in enumerate(sizes)],
                )

    def test_source_bound(self):
        for cap in (13, 1024):
            r = execute(bounded(13), "auto", [13, 14, 1024, 1], cap=cap)
            self.assertEqual(
                (r.returncode, r.stdout, r.stderr), (0, "273\n0\n0\n39\n", "")
            )

    def trap(self, reason, source=None, **opts):
        errors = []
        for mode in (None, "hoist", "auto", "reserve"):
            r = execute(source or nova("six"), mode, [5], **opts)
            self.assertLess(r.returncode, 0)
            self.assertIn(reason, r.stderr)
            errors.append(r.stderr)
        self.assertEqual(len(set(errors)), 1)

    def test_failure_order(self):
        self.trap("overflow", cap=3, overflow=3)
        self.trap("stack capacity", cap=3, overflow=4)
        self.trap("stack capacity", source=bounded(13), cap=3)
        self.trap("overflow", overflow=2)
        self.trap("index out of range", source=nova("one").replace("a0[i]", "a0[i+1]"))

    @unittest.skipUnless(sys.platform == "linux", "mmap")
    def test_reservation(self):
        self.trap("stack reservation failed", fail=4, overflow=0)
