"""Ablate loop-local descriptor caching and trailing index proofs."""

from statistics import median

import runtime
import compact_time as ct
from versus_c.llvm01 import cursor

MODES = cursor.MODES
SEED = 201392
TASKS = ct.TASKS


class Kernel(ct.Kernel):
    @property
    def backend(self):
        return "llvm" if self.mode in MODES else self.mode

    def generate(self):
        if self.mode in MODES:
            return cursor.lower(self.text, self.mode)
        return super().generate()


def maker(task, mode):
    return Kernel(ct.source(mode), mode)


def workload(task):
    modes = ct.MODES + MODES[1:]
    pairs = tuple(("llvm", m) for m in MODES)
    pairs += tuple((m, "both") for m in modes if m != "llvm")
    pairs += tuple((m, "llvm") for m in ("c", "gcc", "clang", "skip"))
    pairs += (("c", "c"),)
    return ct.workload(task, modes, pairs, Kernel)


class Study(ct.Study):
    def replay(self, root):
        groups = super().replay(root)
        old = runtime.HERE / "compact_speed"
        assert (root / "inputs.csv").read_bytes() == (old / "inputs.csv").read_bytes()
        refs = {
            (r["case"], r["tool"], r["mode"]): r["obj"]
            for r in runtime.read(old / "builds.csv")
        }
        for r in runtime.read(root / "builds.csv"):
            if r["mode"] in ct.MODES:
                assert r["obj"] == refs[r["case"], r["tool"], r["mode"]]
        return groups


def report(groups):
    ct.read_time.report(
        groups, orders=ct.ORDERS, candidates=dict.fromkeys(TASKS, ("llvm", "both"))
    )
    ratios = ct.read_time.ratios
    for m in MODES[1:]:
        rows = [ratios(v) for k, v in groups.items() if k[3:] == ("llvm", m)]
        print(
            m,
            "10% faster",
            sum(x[0] <= 0.90 for x in rows),
            "robust direction",
            sum(max(x) < 1 for x in rows),
        )
    for label in ct.ORDERS:
        print(
            label,
            [
                (
                    a,
                    round(
                        100
                        * (
                            median(
                                ratios(v)[0]
                                for k, v in groups.items()
                                if k[3:] == (a, "both") and k[2].endswith(label)
                            )
                            - 1
                        ),
                        2,
                    ),
                )
                for a in ("c", "skip", "llvm", "fields", "bound")
            ],
        )
    for k, g in sorted(groups.items()):
        r = ratios(g)[0]
        if k[3] == k[4] and abs(r - 1) > 0.05:
            print("noise", k, round((r - 1) * 100, 2))


if __name__ == "__main__":
    study = Study({t: workload(t) for t in TASKS}, SEED, 32, ct.DRIVER)
    runtime.cli(study, runtime.HERE / "cursor_speed", report)
