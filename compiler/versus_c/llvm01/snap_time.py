"""Independently retain the array length, data pointer or both."""

import runtime
import write_time as wt
from versus_c.llvm01 import descriptor

MODES = descriptor.MODES
TASKS = wt.TASKS


class Kernel(wt.Kernel):
    @property
    def backend(self):
        return "llvm"

    def generate(self):
        return descriptor.lower(self.text, self.mode)


def maker(task, mode):
    return Kernel(wt.source(task, "llvm"), mode)


def workload(task):
    base = wt.workload(task)
    kernels = {**base.kernels, **{m: maker(task, m) for m in MODES}}
    pairs = tuple(("llvm", m) for m in MODES)
    pairs += tuple((m, "snapshot") for m in kernels if m not in ("llvm", "snapshot"))
    pairs += tuple((m, "llvm") for m in ("c", "gcc", "clang"))
    return wt.rk.Case(kernels, base.samples, pairs, base.verify)


class Study(wt.Writes):
    def replay(self, root):
        groups = super().replay(root)
        refs = {
            (r["case"], r["tool"], r["mode"]): r["obj"]
            for r in runtime.read(runtime.HERE / "writes/builds.csv")
        }
        for r in runtime.read(root / "builds.csv"):
            if r["mode"] not in MODES[1:]:
                assert refs[r["case"], r["tool"], r["mode"]] == r["obj"]
        return groups


def report(groups):
    wt.read_time.report(
        groups, orders=wt.ORDERS, candidates=dict.fromkeys(TASKS, ("llvm", "snapshot"))
    )
    for mode in MODES[1:]:
        for task in TASKS:
            rows = [
                wt.read_time.ratios(v)
                for k, v in groups.items()
                if k[0] == task and k[3:] == ("llvm", mode)
            ]
            print(
                task,
                mode,
                sum(x[0] <= 0.90 for x in rows),
                sum(max(x) < 1 for x in rows),
            )
    for k, g in sorted(groups.items()):
        r = wt.read_time.ratios(g)[0]
        if k[3] == k[4] and abs(r - 1) > 0.05:
            print("noise", k, round((r - 1) * 100, 2))


if __name__ == "__main__":
    study = Study({t: workload(t) for t in TASKS}, 201319, 32, wt.DRIVER)
    runtime.cli(study, runtime.HERE / "snap", report)
