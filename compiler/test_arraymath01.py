"""Differential checks for guarded i32 array arithmetic and exact traps."""

import os
import random
import struct
import subprocess as sp
import tempfile
import unittest
from pathlib import Path

from nova01 import Compiler
from versus_c.lanes.kernels import nova

HI = 2**31 - 1
LO = -(2**31)
DRIVER = r"""
#include <assert.h>
int main(void) {
    int32_t data[1024];
    uint32_t n;
    while (fread(&n, sizeof n, 1, stdin)) {
        assert(n <= 1024 && fread(data, sizeof(*data), n, stdin)==n);
        Array_0_i32 xs = {.len=n, .data=data};
        printf("%d\n",fn_kernel(&xs));
        for(size_t i=0;i<sizeof lanes_Array_0_i32/sizeof(NStack);++i)
            assert(!lanes_Array_0_i32[i].top && !lanes_Array_0_i32[i].depth);
    }
}
"""


def compile_app(path, text, fast, cap=1024, static=False):
    c = Compiler(text, array_layout="reserve" if fast else None, array_math=fast)
    code = c.build(library=True) + DRIVER
    if fast:
        assert c.info["kernel"].get("array_math")
    flags = ["-O3", "-march=native", f"-DNOVA_CAP={cap}"]
    if static:
        flags.append("-DNOVA_STATIC_STACKS")
    if os.getenv("LANE_SANITIZE"):
        flags += [
            "-fsanitize=address,undefined",
            "-fno-sanitize-recover=all",
            "-no-pie",
        ]
    sp.run(
        ["cc", *flags, "-x", "c", "-", "-o", path], check=True, text=True, input=code
    )
    return path


def execute(app, cases):
    data = b"".join(struct.pack(f"=I{len(xs)}i", len(xs), *xs) for xs in cases)
    r = sp.run([app], input=data, capture_output=True, check=False, timeout=10)
    return r.returncode, r.stdout, r.stderr


class ArrayMath(unittest.TestCase):
    def compare(self, text, cases, traps=(), **options):
        with tempfile.TemporaryDirectory() as d:
            base = compile_app(Path(d) / "base", text, False, **options)
            expected = execute(base, cases)
            self.assertEqual((expected[0], expected[2]), (0, b""))
            refs = []
            for xs, reason in traps:
                ref = execute(base, [xs])
                self.assertLess(ref[0], 0)
                self.assertIn(reason, ref[2])
                refs.append((xs, ref))
            for mode in (True, "inline", "fold"):
                with self.subTest(mode=mode):
                    fast = compile_app(Path(d) / "fast", text, mode, **options)
                    self.assertEqual(execute(fast, cases), expected)
                    for xs, ref in refs:
                        self.assertEqual(execute(fast, [xs]), ref)

    def test_fold_or_keep(self):
        for suffix, folded in (
            ("return total", True),
            ("return total + a1[0]", False),
            ("if a0.len > 0 { return total + a1[0] }\nreturn total", False),
        ):
            text = nova("six").replace("return total", suffix)
            c = Compiler(text, array_layout="reserve", array_math="fold")
            code = c.build()
            self.assertEqual("uint32_t subtotal" in code, folded)
            self.assertEqual("uint32_t bits_a0" in code, not folded)
        # One negative shift, nonzero accumulator, post-loop reads from
        # two different outputs, and replay followed by fast re-entry.
        text = (
            nova("six")
            .replace("x + 2", "x - 99")
            .replace("var total: i32 = 0", "var total: i32 = 7")
        )
        cases = [[-7, 0, 3], [50_000_000, -50_000_000] * 64, [-50] * 31]
        self.compare(text, cases, [([LO], b"overflow")])
        live = text.replace("return total", "return total + a1[0] + a5[1]")
        self.compare(live, cases, [([LO], b"overflow")])

    def test_proof_boundary(self):
        # For two additions of x+1 the bound permits x up to HI//2-1.
        x = HI // 2 - 1
        self.compare(
            nova("one"),
            [[x, x], [x + 1, -x], [-x, -x], [1]],
            [([x + 1, x + 1], b"overflow")],
        )
        with self.assertRaises(ValueError):
            Compiler(nova("one"), array_layout="reserve", array_math="unknown")

    def test_tails_and_reuse(self):
        rng = random.Random(5271)
        cases = [
            [rng.randrange(-1000, 1001) for _ in range(n)]
            for n in [*range(70), 127, 128, 129, 255, 256, 1023, 1024, 0, 1]
        ]
        cases.extend([[50_000_000, -50_000_000] * 64, [1, 2, 3]])
        self.compare(
            nova("twenty"),
            cases,
            [
                ([0] * j + [HI - 7] + [0] * 32, b"overflow")
                for j in (0, 7, 15, 16, 31, 32)
            ],
        )
        self.compare(nova("branches"), cases, static=True)

    def test_prefix_and_input_extremes(self):
        # The final mathematical sum would fit after cancellation, but a
        # prefix of the reverse sum overflows. Preserve that exact error.
        self.compare(
            nova("one"),
            [[], [HI - 1], [LO], [LO, HI - 1], [HI - 2, -HI]],
            [
                ([-100, 100, HI - 1], b"overflow"),
                ([100, -100, LO], b"overflow"),
                ([HI], b"overflow"),
            ],
        )
        self.compare(
            nova("one").replace("x + 1", "x - 1"),
            [[LO + 1], [HI], [LO + 1, HI]],
            [([LO], b"overflow")],
        )
        self.compare(
            nova("one").replace("x + 1", f"x + {HI}"),
            [[LO], [0], [-HI] * 32],
            [([1], b"overflow")],
        )

    def test_capacity_order(self):
        self.compare(
            nova("six"),
            [[], [0] * 3],
            [([0, 0, 0, HI], b"overflow"), ([0, 0, 0, 1, HI], b"stack capacity")],
            cap=3,
        )

    def test_retained_values_and_initial_sum(self):
        text = (
            nova("one")
            .replace("var total: i32 = 0", "var total: i32 = 100")
            .replace("return total", "return total + a0[0]")
        )
        self.compare(
            text,
            [[1], [1, -10, 12], [0] * 100],
            [([HI - 50], b"overflow"), ([], b"index out of range")],
        )

    def test_declines(self):
        with self.assertRaises(ValueError):
            Compiler(nova("one"), array_math=True)
        for old, new in (
            ("x + 1", "x * 1"),
            ("a0[i]", "a0[i+1]"),
            ("i = i - 1", "i = i - 2"),
            ("return total", "return total + a0[i]"),
            ("return total", "if p == 0 { return 1 }\nreturn total"),
            ("total + a0[i]", "total + a0[i] + a0[i]"),
            ("xs[p]", "xs[p+1]"),
        ):
            c = Compiler(
                nova("one").replace(old, new), array_layout="reserve", array_math=True
            )
            c.build()
            self.assertNotIn("array_math", c.info["kernel"])
