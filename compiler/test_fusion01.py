"""Cross-check full results, frame lifetimes, and the first diagnostic."""

import os
import subprocess as sp
import tempfile
import unittest
from pathlib import Path

from nova01 import Compiler, Error

WORK = (Path(__file__).parent / "versus_c/fusion/work.nova").read_text()
PROBE = r"""
#include <assert.h>
int main(int argc, char **argv) {
    size_t count = sizeof(lanes_Array_0_i32)/sizeof(NStack);
    if (argc>1) {
        size_t free_lanes=strtoul(argv[1],NULL,10);
        for (size_t j=free_lanes;j<count;++j)
            (void)open_Array_0_i32(NULL,"probe");
        Array_0_i32 empty={0};
        return fn_pipeline(&empty);
    }
    int32_t buf[100];
    size_t n;
    while (scanf("%zu",&n)==1) {
        assert(n<100);
        for (size_t i=0;i<n;++i) assert(scanf("%d",&buf[i+1])==1);
        Array_0_i32 a={.data=buf+1,.len=n};
        printf("%d\n",fn_pipeline(&a));
        for (size_t j=0;j<count;++j)
            assert(!lanes_Array_0_i32[j].depth && !lanes_Array_0_i32[j].top);
    }
    return 0;
}
"""


def compile_source(text, mode="auto", fuse=True):
    c = Compiler(text, opt_ranges=True, loop_ir=mode, fuse_loops=fuse)
    code = c.build(True)
    return c.info["pipeline"].get("fusion"), code


def variants(root, text):
    flags = ["-O2", "-std=c11", "-pedantic-errors", "-march=native", "-DNOVA_CAP=64"]
    if os.getenv("FUSION_SANITIZE"):
        flags += [
            "-fsanitize=address,undefined",
            "-fno-sanitize-recover=all",
            "-no-pie",
        ]
    for name in ("staged", "portable", "auto", "fallback"):
        app = root / name
        plan, code = compile_source(
            text, "portable" if name == "portable" else "auto", name != "staged"
        )
        assert bool(plan) == (name != "staged")
        more = ["-U__AVX2__", "-DNOVA_STATIC_STACKS"] if name == "fallback" else []
        sp.run(
            ["cc", *flags, *more, "-x", "c", "-", "-o", app],
            text=True,
            input=code + PROBE,
            check=True,
        )
        yield app


def rows(cases):
    return "".join(f"{len(xs)} " + " ".join(map(str, xs)) + "\n" for xs in cases)


class Fusion(unittest.TestCase):
    def test_plan(self):
        self.assertIsNone(compile_source(WORK, fuse=False)[0])
        base, code = compile_source(WORK)
        self.assertTrue(base["monotone"])
        self.assertIn("_mm256_cvtepu32_epi64", code)
        self.assertNotIn("_mm256", compile_source(WORK, None)[1])
        other = (
            WORK.replace("shifted", "mapped")
            .replace("keep", "retain")
            .replace("xs", "data")
            .replace("v >= 0", "0 <= v")
        )
        other = other.replace("data[i] + 7", "7 + data[i]")
        self.assertEqual(compile_source(other)[0], base)
        self.assertFalse(
            compile_source(WORK.replace("v >= 0", "v != 0"))[0]["monotone"]
        )

    def test_decline(self):
        for old, new in [
            ("let shifted", "let observed = selected.len\n    let shifted"),
            ("sum(&shifted)", "sum(&selected)"),
            ("shift(&selected)", "shift(&xs)"),
            ("output.push(v)", "output.push(v + 1)"),
            ("xs[i] + 7", "xs[i] - 7"),
            ("value + xs[i]", "value - xs[i]"),
            ("value: i32 = 0", "value: i32 = 1"),
            ("let v = xs[i]", "let unused = xs[i] + 1\n        let v = xs[i]"),
            ("while i < xs.len", "while i < xs.len && i < 10"),
        ]:
            with self.subTest(new=new):
                self.assertIsNone(compile_source(WORK.replace(old, new))[0])
        with self.assertRaises(Error):
            compile_source(WORK.replace("shift(&selected)", "shift(&missing)"))

    def check_cases(self, text, cases, expected, traps):
        with tempfile.TemporaryDirectory() as d:
            for app in variants(Path(d), text):
                with self.subTest(backend=app.name):
                    out = sp.check_output([app], input=rows(cases), text=True)
                    self.assertEqual(list(map(int, out.split())), expected)
                    for xs, diagnostic in traps:
                        args = [app, str(xs)] if isinstance(xs, int) else [app]
                        inp = "" if isinstance(xs, int) else rows([xs])
                        r = sp.run(args, check=False, input=inp, text=True, capture_output=True)
                        self.assertLess(r.returncode, 0)
                        self.assertEqual(r.stderr, diagnostic + "\n")

    def test_masks_limits_and_diagnostics(self):
        top = 2**31 - 1
        cases = [
            [i if (m >> (i % 8)) & 1 else -i - 1 for i in range(n)]
            for n in range(65)
            for m in range(256)
        ]
        cases += [[-1] * 65, [-1] + [0] * 64, [top - 7], [-(2**31)] * 8 + [0]]
        traps = [
            ([top - 7, 0], "26:17: Nova trap: overflow"),
            ([top - 7, 0, top], "16:21: Nova trap: overflow"),
            ([-1] * 7 + [top], "16:21: Nova trap: overflow"),
            ([top] + [0] * 64, "6:21: Nova trap: stack capacity"),
            (0, "2:5: Nova trap: no free data stack"),
            (1, "13:5: Nova trap: no free data stack"),
        ]
        self.check_cases(
            WORK, cases, [sum(x + 7 for x in xs if x >= 0) for xs in cases], traps
        )

    def test_prefix_and_cancellation(self):
        top = 2**31 - 1
        cases = [[], [0, 0], [1, -15], [top - 7, -50, 0], [-(2**31), -14]]
        traps = [
            ([top - 7, 1, -100], "26:17: Nova trap: overflow"),
            ([-(2**31), -15, 100], "26:17: Nova trap: overflow"),
            ([top - 7, 1, -100, top], "16:21: Nova trap: overflow"),
        ]
        self.check_cases(
            WORK.replace("v >= 0", "v != 0"),
            cases,
            [sum(x + 7 for x in xs if x != 0) for xs in cases],
            traps,
        )

    def test_masked_overflow(self):
        xs = [2**31 - 1, 17, 0, -1] * 6 + [17]
        self.check_cases(WORK.replace("v >= 0", "v == 17"), [xs], [7 * 24], [])
