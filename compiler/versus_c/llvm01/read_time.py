"""Reproducible whole-array comparisons, balanced within each input order."""

from statistics import median

import runtime
from read_kernels import (
    BASES,
    DRIVER,
    TASKS,
    SIZES,
    ORDERS,
    SEED,
    ROUNDS,
    invoke,
    workload,
)
from versus_c.residue.kernels import TOOLCHAINS
from versus_c.pipeline.report import ratios, band


class Reads(runtime.Scalar):
    invoke = staticmethod(invoke)


def comparisons(groups, candidates, orders=ORDERS):
    for task, modes in candidates.items():
        for tool in TOOLCHAINS:
            for n in SIZES:
                for mode in modes:
                    bases = BASES if mode == "llvm" else BASES + ("llvm",)
                    rows = [
                        [
                            groups[task, tool, f"{n}-{label}", b, mode]
                            for label in orders
                        ]
                        for b in bases
                    ]
                    worst = [max(ratios(g)[0] for g in row) for row in rows]
                    peak = max(x[4] for row in rows for g in row for x in g)
                    ok = max(worst) <= 1.10 and peak <= 32768
                    yield task, tool, n, mode, ok, peak, worst


def report(groups, *, candidates=None, orders=ORDERS):
    if candidates is None:
        candidates = {
            t: ("llvm", "multiple") if t == "count" else ("llvm",) for t in TASKS
        }
    print("pairs", sum(map(len, groups.values())))
    passed = {}
    for task, tool, n, mode, ok, peak, worst in comparisons(groups, candidates, orders):
        print(
            "group",
            task,
            tool,
            n,
            mode,
            int(ok),
            peak,
            *(round((s - 1) * 100, 2) for s in worst),
        )
        passed.setdefault(mode, []).append(ok)
    for mode, oks in passed.items():
        print("passed", mode, sum(oks), len(oks))
    for a, b in sorted({k[-2:] for k in groups}):
        rows = [ratios(g)[0] for k, g in groups.items() if k[-2:] == (a, b)]
        print(
            "summary",
            a,
            b,
            band(rows),
            round((median(rows) - 1) * 100, 2),
            sum(abs(r - 1) > 0.05 for r in rows),
            sum(r <= 1.10 for r in rows),
            len(rows),
        )


def study():
    return Reads({task: workload(task) for task in TASKS}, SEED, ROUNDS, DRIVER)


if __name__ == "__main__":
    runtime.cli(study(), runtime.HERE / "reads", report)
