"""Frozen gates on unmeasured sizes, with pairwise amortization of object cost."""

from array import array
from random import Random

import power_time as pt
import runtime
from payback import estimate
from versus_c.pipeline.report import ratios

SEED = 201316
REPS = {31: 32768, 32: 32768, 257: 4096, 1024: 1024, 65536: 16, 131071: 8}
ORDERS = ("random", "sorted")
PAIRS = (
    (("llvm", "llvm"), ("proof", "both"))
    + tuple((a, b) for a in ("llvm", "mask", "goose") for b in ("proof", "both"))
    + tuple((a, "both") for a in ("c", "cpp", "rust", "gcc", "clang"))
)


def case(task):
    base = pt.case(task)
    kernels = {k: v for k, v in base.kernels.items() if k not in ("split", "tuned")}
    rng = Random(SEED)
    samples = {}
    for n, reps in REPS.items():
        seq = [rng.getrandbits(64) for _ in range(n)]
        for label, xs in zip(
            ORDERS, (seq, sorted(seq, key=lambda x: x % n)), strict=True
        ):
            samples[f"{n}-{label}"] = (
                array("Q", xs),
                [pt.spread.model(task, xs)],
                reps // (2 if task == "double" else 1),
            )
    return pt.spread.rk.Case(kernels, samples, PAIRS, base.verify)


class Transfer(pt.spread.read_time.Reads):
    def replay(self, root):
        groups = super().replay(root)
        refs = {
            (r["case"], r["tool"], r["mode"]): r["obj"]
            for r in runtime.read(runtime.HERE / "power/builds.csv")
        }
        for r in runtime.read(root / "builds.csv"):
            assert r["obj"] == refs[r["case"], r["tool"], r["mode"]]
        self.payback = list(estimate(root, runtime.HERE / "power_cost.csv", "both"))
        return groups

    def summary(self, groups):
        def power(order):
            n = int(order.split("-")[0])
            return n & (n - 1) == 0

        pt.describe(groups, power)
        passing = {"proof": 0, "both": 0, "general": 0}
        for task in pt.TASKS:
            for tool in pt.spread.TOOLCHAINS:
                for n in REPS:

                    def worst(a, b):
                        return max(
                            ratios(groups[task, tool, f"{n}-{label}", a, b])[0]
                            for label in ORDERS
                        )

                    proof = worst("llvm", "proof")
                    both = worst("llvm", "both")
                    mask = worst("mask", "both")
                    passing["proof"] += int(proof <= 1.10)
                    if n & (n - 1) == 0:
                        passing["both"] += int(both <= 0.8 and mask <= 1.1)
                    else:
                        passing["general"] += int(both <= 1.1)
                    print(
                        "point",
                        task,
                        tool,
                        n,
                        pt.pct(proof),
                        pt.pct(both),
                        pt.pct(mask),
                    )
        print("passed", passing)
        for task, tool, label, extra, saved, calls in self.payback:
            if label.split("-")[0] in ("65536", "1024"):
                print(
                    "calls", task, tool, label, round(extra, 3), round(saved, 2), calls
                )
        print("peak", max(max(row[3:]) for g in groups.values() for row in g))


if __name__ == "__main__":
    study = Transfer(
        {task: case(task) for task in pt.TASKS}, SEED, 32, pt.spread.rk.DRIVER
    )
    runtime.cli(study, runtime.HERE / "power_transfer", study.summary)
