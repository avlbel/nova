"""Throughput of filtering records in place, including the frame update."""

from array import array
import os
from random import Random
import subprocess as sp

import runtime
import read_kernels as rk
import read_time
from llvm_backend01 import backend
from nova01 import Compiler
from verify import cc_flags

HERE = runtime.HERE
HEADER = (HERE / "compact_abi.h").read_text()
DRIVER = (
    (HERE / "compact_driver.c")
    .read_text()
    .replace('#include "compact_abi.h"', HEADER)
    .encode()
)
NOVA = (
    (HERE.parents[1] / "examples/v01/compact.nova")
    .read_text()
    .split("fn main")[0]
    .replace("fn compact(", "fn work(")
)
MODES = ("c", "skip", "cpp", "rust", "goose", "gcc", "clang", "llvm")
PAIRS = tuple(("c", m) for m in MODES) + tuple(
    (m, "llvm") for m in ("skip", "gcc", "clang", "goose", "llvm")
)
ORDERS = ("random", "prefix", "regular")
TASKS = {"low": 1, "half": 4, "high": 7}
SEED = 201391


def source(mode):
    if mode == "rust":
        return (HERE / "compact.rs").read_text()
    if mode == "goose":
        return (HERE / "compact.goose").read_text()
    if mode == "cpp":
        return (
            HEADER.replace("_Static_assert", "static_assert")
            + """
#include <algorithm>
extern "C" size_t fn_work(Array_0_Item *a) {
    auto begin=a->data;
    auto end=std::remove_if(begin,begin+a->len,
        [](const S_Item &x) { return x.f_stock<=0; });
    return finish(a,end-begin);
}
"""
        )
    if mode in ("c", "skip"):
        prefix = (
            "while (write<n && p[write].f_stock>0) ++write;" if mode == "skip" else ""
        )
        return (
            HEADER
            + f"""
size_t fn_work(Array_0_Item *a) {{
    S_Item *p=a->data;
    size_t n=a->len, write=0;
    {prefix}
    for (size_t read=write;read<n;++read) {{
        S_Item item=p[read];
        if (item.f_stock>0) p[write++]=item;
    }}
    return finish(a,write);
}}
"""
        )
    return NOVA


class Kernel(rk.Kernel):
    def generate(self):
        if self.backend == "llvm":
            return backend.lower(self.text, library=True)[0]
        if self.mode in ("gcc", "clang"):
            return Compiler(self.text, compact=True).build(True)
        return self.text


def model(xs):
    kept = array("Q", (x for x in xs if 0 < (x >> 32) < 2**31))
    return array("Q", [len(kept)]) + kept + xs[len(kept) :]


def word(i, stock):
    return ((stock & 0xFFFFFFFF) << 32) | (i & 0xFFFFFFFF)


def samples(fraction):
    rng = Random(SEED)
    for n, reps in zip(rk.SIZES, (65536, 512, 16), strict=True):
        values = []
        for i in range(n):
            good = ((i + 1) * fraction // 8) != (i * fraction // 8)
            stock = (
                rng.randint(1, 2**31 - 1) if good else rng.choice([0, -1, -2147483648])
            )
            values.append(word(i, stock))
        shuffled = values.copy()
        rng.shuffle(shuffled)
        prefix = sorted(values, key=lambda x: not 0 < (x >> 32) < 2**31)
        for label, seq in zip(ORDERS, (shuffled, prefix, values), strict=True):
            xs = array("Q", seq)
            ys = model(xs)
            assert ys[0] == n * fraction // 8
            yield f"{n}-{label}", (xs, ys, reps)


def invoke(exe, xs, reps):
    p = sp.run(
        [exe, str(len(xs)), str(reps)],
        input=xs.tobytes(),
        cwd=exe.parent,
        capture_output=True,
        timeout=45,
        env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"),
    )
    assert not p.returncode and not p.stderr, (
        exe,
        len(xs),
        p.returncode,
        p.stderr[:400],
    )
    raw = array("Q", p.stdout)
    assert len(raw) == len(xs) + 3 and min(raw[:2]) > 0
    return raw[2:], raw[0], raw[1]


def verify(exe, kernel):
    for stocks in (
        [],
        [0],
        [1],
        [-1],
        [1, 1, 1],
        [-1, 0, 0],
        [2**31 - 1, -(2**31), 0, 1, -1],
        [0, 2, 2, 2, 0],
        [0, 1] * 19,
    ):
        xs = array("Q", (word(-1, x) for x in stocks))
        assert invoke(exe, xs, 3)[0] == model(xs)


def workload(task, modes=MODES, pairs=PAIRS, kernel=Kernel):
    kernels = {m: kernel(source(m), m) for m in modes}
    return rk.Case(kernels, dict(samples(TASKS[task])), pairs, verify)


class Study(runtime.Scalar):
    invoke = staticmethod(invoke)

    def prepare(self, tmp, sanitize=False, inspect=False):
        result = super().prepare(tmp, sanitize, inspect)
        if sanitize:
            for mode, kernel in self.cases["low"].kernels.items():
                if kernel.backend != "llvm":
                    continue
                ir = kernel.generate().replace(") {\n", ") sanitize_address {\n")
                src = tmp / "probe.ll"
                src.write_text(ir)
                exe = tmp / "probe"
                driver = tmp / "host.c"
                driver.write_bytes(self.driver_bytes)
                sp.run(
                    ["clang", "-O2", *cc_flags("clang", True), driver, src, "-o", exe],
                    check=True,
                )
                symbols = sp.check_output(
                    ["objdump", "-d", "--disassemble=fn_work", exe], text=True
                )
                assert (
                    "__asan_report_load" in symbols and "__asan_report_store" in symbols
                )
                verify(exe, kernel)
                for case in self.cases.values():
                    for xs, ys, _ in case.samples.values():
                        assert invoke(exe, xs, 2)[0] == ys
                print("IR ASan ok", mode)
        return result


def report(groups):
    read_time.report(groups, orders=ORDERS, candidates=dict.fromkeys(TASKS, ("llvm",)))
    for k, g in sorted(groups.items()):
        if k[3] == k[4] and abs(read_time.ratios(g)[0] - 1) > 0.05:
            print("noise", k, round((read_time.ratios(g)[0] - 1) * 100, 2))


if __name__ == "__main__":
    study = Study({task: workload(task) for task in TASKS}, SEED, 32, DRIVER)
    runtime.cli(study, HERE / "compact_speed", report)
