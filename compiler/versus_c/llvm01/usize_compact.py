"""One external Array<usize>, including the frame, guard words and inactive tail."""

from array import array
from dataclasses import dataclass
import os
from pathlib import Path
from random import Random
import signal
import subprocess as sp

import compact_time as compact
import external_check
from nova01 import Compiler

HERE = Path(__file__).resolve().parent
SIZES = compact.rk.SIZES
ORDERS = compact.ORDERS
TASKS = compact.TASKS
B4 = ("owner", "counter")
MODES = ("c", "skip", "cpp", "rust", "goose", "c11", *B4, "llvm")
PAIRS = tuple(("c", m) for m in MODES) + (("c11", "owner"), ("counter", "owner"))
invoke = compact.invoke


def change(text, old, new, count=1):
    assert text.count(old) == count, (old, text.count(old), count)
    return text.replace(old, new)


NOVA = (HERE / "usize_work.nova").read_text()
example, marker, _ = external_check.module("usize").partition("fn add(")
assert marker and NOVA == change(example.rstrip(), "fn compact(", "fn work(") + "\n"
assert NOVA.count("items.truncate(write)") == 1

# Retain the checked finalization from the record benchmark and the word ABI.
_, marker, tail = compact.HEADER.partition("static inline size_t finish(")
assert marker
HEADER = (
    '#include <stdint.h>\n#include <stdlib.h>\n#ifdef GOOSE\n#include "go.h"\n#endif\n'
    + (compact.HERE / "array_abi.h").read_text()
    + marker + change(tail, "Array_0_Item", "Array_0_usize")
)


def driver():
    text = (compact.HERE / "compact_driver.c").read_text()
    text = change(text, "Array_0_Item", "Array_0_usize", 4)
    text = change(text, "S_Item", "size_t", 4)
    text = change(text, "sl_Item_g", "sl_u64")
    text = change(text, "STOCK(source[i])>0", "source[i]!=0")
    text = change(text, '#include "compact_abi.h"', HEADER)
    # A fourth argument selects a clock-free call, optionally with a bad frame.
    text = change(text, "if (argc != 3) return 2;", """if (argc != 3 && argc != 4) return 2;
    const char *test = argc == 4 ? argv[3] : NULL;""")
    text = change(text, "uint64_t t=stamp();", """if (test) {
            if (!strcmp(test, "null")) a->frame.stack=NULL;
            else if (!strcmp(test, "covered")) ++stack->depth;
            else if (!strcmp(test, "short")) stack->capacity=1;
            else if (!strcmp(test, "both")) { ++stack->depth; stack->capacity=1; }
            else if (strcmp(test, "check")) return 9;
        }
        uint64_t t=test ? 0 : stamp();""")
    text = change(text, "t=stamp()-t;", "if (!test) t=stamp()-t;")
    return change(text, "!peak || !elapsed", "!peak || (!test && !elapsed)").encode()


DRIVER = driver()


def source(mode):
    if mode in (*B4, "c11", "llvm"):
        return NOVA
    text = compact.source(mode)
    if mode == "rust":
        text = change(text, """#[repr(C)]
#[derive(Clone, Copy)]
pub struct Item { id: i32, stock: i32 }
""", "")
        text = change(text, "*mut Item", "*mut usize")
        return change(text, "item.stock > 0", "item != 0")
    if mode == "goose":
        text = change(text, "struct Item { id: i32, stock: i32 }\n\n", "")
        text = change(text, "Item[:]", "u64[:]")
        return change(text, "item.stock > 0", "item != 0")
    if mode == "cpp":
        def cpp(header):
            return header.replace("_Static_assert", "static_assert").replace("_Alignof", "alignof")

        text = change(text, cpp(compact.HEADER), cpp(HEADER))
        text = change(text, "S_Item", "size_t")
        text = change(text, "x.f_stock<=0", "x==0")
    else:
        assert mode in ("c", "skip")
        text = change(text, compact.HEADER, HEADER)
        text = change(text, "S_Item", "size_t", 2)
        text = change(text, ".f_stock>0", "!=0", 2 if mode == "skip" else 1)
    return change(text, "Array_0_Item", "Array_0_usize")


@dataclass(frozen=True)
class Kernel(compact.Kernel):
    kit: Path | None = None
    archived: str | None = None

    def generate(self):
        if self.mode in B4:
            if self.kit is None:
                assert self.archived is not None
                return self.archived
            assert self.archived is None
            return sp.check_output(
                ["bash", self.kit / "c11.sh"], input=self.text.encode(), timeout=30
            ).decode()
        if self.mode == "c11":
            return Compiler(self.text, compact=True).build(True)
        return super().generate()


def model(xs):
    kept = array("Q", filter(bool, xs))
    return array("Q", [len(kept)]) + kept + xs[len(kept):]


def samples(fraction, seed):
    rng = Random(seed)
    for n, reps in zip(SIZES, (65536, 512, 16), strict=True):
        values = [
            rng.randrange(1, 2**64) if (i + 1) * fraction // 8 != i * fraction // 8 else 0
            for i in range(n)
        ]
        shuffled = values.copy()
        rng.shuffle(shuffled)
        prefix = sorted(values, key=lambda x: x == 0)
        for label, seq in zip(ORDERS, (shuffled, prefix, values), strict=True):
            xs = array("Q", seq)
            ys = model(xs)
            assert ys[0] == n * fraction // 8
            yield f"{n}-{label}", (xs, ys, reps)


def untimed(exe, xs, reps, test):
    return sp.run(
        [exe, str(len(xs)), str(reps), test],
        input=xs.tobytes(), cwd=exe.parent, capture_output=True, timeout=30,
        env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"),
    )


def check(exe, xs, reps):
    p = untimed(exe, xs, reps, "check")
    assert not p.returncode and not p.stderr, (exe, p.returncode, p.stderr[:500])
    raw = array("Q", p.stdout)
    assert len(raw) == len(xs) + 3 and raw[0] == 0 and raw[1] > 0
    return raw[2:], raw[0], raw[1]


def verify(exe, kernel):
    top = 2**64 - 1
    for words in (
        [], [0], [1], [top], [0] * 33, [top] * 33,
        [0, 2, 2, 2, 0], [0, 1] * 19, [1, 0, top, 2**63, 0, top - 1],
    ):
        xs = array("Q", words)
        assert check(exe, xs, 3)[0] == model(xs), (kernel.mode, words)


def faults(exe, kernel):
    xs = array("Q", [0, 1, 0, 2])
    for test in ("null", "covered", "short", "both"):
        p = untimed(exe, xs, 1, test)
        assert (p.returncode, p.stdout) == (-signal.SIGABRT, b""), (exe, test, p.stderr[:500])
        if kernel.mode in (*B4, "c11", "llvm"):
            reason = "stack capacity" if test == "short" else "covered stack frame"
            assert p.stderr == f"14:5: Nova trap: {reason}\n".encode(), (exe, test, p.stderr)
        else:
            assert not p.stderr, (exe, test, p.stderr)
