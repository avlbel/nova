"""Two independent controls: sparse addresses and single-loop counters."""

from array import array
from random import Random
from statistics import median

import runtime
import div_time
import read_kernels as rk
import read_time
from versus_c.llvm01 import accumulate, divisor
from versus_c.pipeline.report import ratios
from versus_c.residue.kernels import TOOLCHAINS

INDIRECT = ("gather", "double")
COUNTERS = ("count", "small")
TASKS = INDIRECT + COUNTERS
CHOICES = ("llvm", "fast")
SIZES = (4096, 131071)
ORDERS = ("random", "sorted")
SEED = 201310
C_HELPER = """#include <stdint.h>
static inline size_t rem64(size_t x,size_t d,size_t factor) {
    size_t q = ((__uint128_t)x * factor) >> 64;
    size_t r = x - q*d;
    return r >= d ? r-d : r;
}
"""


def code(task, mode):
    if task in INDIRECT:
        if mode != "tuned":
            return div_time.code(task, mode)
        text = div_time.code(task, "c").replace(
            "size_t fn_work", C_HELPER + "size_t fn_work"
        )
        return (
            text.replace(
                "    for (", "    size_t factor = SIZE_MAX/(n ? n : 1);\n    for ("
            )
            .replace("x % n", "rem64(x,n,factor)")
            .replace("y % n", "rem64(y,n,factor)")
        )
    text = rk.source("count", mode)
    return text if task == "count" else text.replace("x % 11 == 0", "x < 65536")


def model(task, xs):
    if task in INDIRECT:
        return div_time.model(task, xs)
    if task == "small":
        return sum(x.bit_length() <= 16 for x in xs)
    return rk.oracle(task, xs)


class Kernel(rk.Kernel):
    @property
    def backend(self):
        return "llvm" if self.mode == "fast" else super().backend

    def generate(self):
        if self.mode == "fast":
            # Use explicit workload metadata, independent of source spelling.
            return self.lowerer(self.text)
        return super().generate()


class Address(Kernel):
    lowerer = staticmethod(divisor.lower)


class Count(Kernel):
    lowerer = staticmethod(accumulate.single)


def maker(task, mode):
    return (Address if task in INDIRECT else Count)(code(task, mode), mode)


def workload(task):
    indirect = task in INDIRECT
    modes = ("c", "cpp", "rust", "goose", "gcc", "clang", "llvm", "fast") + (
        ("tuned",) if indirect else ()
    )
    kernels = {m: maker(task, m) for m in modes}
    pairs = [("c", m) for m in modes if m != "c"] + [("llvm", "llvm")]
    pairs += [("gcc", "llvm"), ("clang", "llvm")]
    pairs += [(m, "fast") for m in ("gcc", "clang", "llvm", "goose")]
    if indirect:
        pairs.append(("tuned", "fast"))
    rng = Random(SEED)
    samples = {}
    for n in SIZES:
        xs = [rng.getrandbits(64 if indirect or i % 2 else 16) for i in range(n)]
        rng.shuffle(xs)
        ordered = sorted(xs, key=(lambda x: x % n) if indirect else None)
        reps = (
            (128 if indirect else 512)
            // (2 if task == "double" else 1)
            // (32 if n > 4096 else 1)
        )
        for label, seq in zip(ORDERS, (xs, ordered), strict=True):
            samples[f"{n}-{label}"] = array("Q", seq), [model(task, seq)], reps

    def verify(exe, kernel):
        for xs in ([], [0], [rk.TOP], [0, 11, 65535, 65536, rk.TOP], [1, 1, 1, 1]):
            assert rk.invoke(exe, array("Q", xs), 2)[0] == [model(task, xs)]

    return rk.Case(kernels, samples, tuple(pairs), verify)


def study():
    return read_time.Reads({t: workload(t) for t in TASKS}, SEED, 32, rk.DRIVER)


def report(groups):
    print("pairs", sum(map(len, groups.values())))
    for tasks in (INDIRECT, COUNTERS):
        for task in tasks:
            for tool in TOOLCHAINS:
                for n in SIZES:
                    passes = []
                    for mode in CHOICES:
                        controls = ("c", "gcc", "clang") + (
                            ("llvm",) if mode == "fast" else ()
                        )
                        rows = [
                            groups[task, tool, f"{n}-{label}", base, mode]
                            for base in controls
                            for label in ORDERS
                        ]
                        assert len(rows) == len(controls) * len(ORDERS)
                        worst = max(ratios(g)[0] for g in rows)
                        peak = max(x[4] for g in rows for x in g)
                        passes.append(int(worst <= 1.10 and peak <= 32768))
                    print("group", task, tool, n, *passes)
        for a, b in sorted({k[-2:] for k in groups if k[0] in tasks}):
            values = [
                ratios(v)[0]
                for k, v in groups.items()
                if k[0] in tasks and k[-2:] == (a, b)
            ]
            print(
                tasks[0],
                a,
                b,
                *(round((f(values) - 1) * 100, 2) for f in (min, median, max)),
                sum(x <= 0.9 for x in values),
                sum(x <= 1.10 for x in values),
                sum(abs(x - 1) > 0.05 for x in values),
            )


if __name__ == "__main__":
    runtime.cli(study(), runtime.HERE / "spread", report)
