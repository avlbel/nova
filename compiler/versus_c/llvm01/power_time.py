"""Cross the two changes at identical lengths and on identical inputs."""

from statistics import median

import near
import runtime
import spread
from versus_c.llvm01 import power
from versus_c.pipeline.report import ratios

TASKS = spread.INDIRECT
MODES = power.MODES
CANDIDATES = MODES[1:]
MANUAL = ("c", "cpp", "rust", "goose", "gcc", "clang", "tuned", "mask")
PAIRS = (
    tuple(("llvm", m) for m in MODES)
    + (("proof", "both"), ("split", "both"), ("mask", "mask"))
    + tuple((base, m) for base in ("mask", "goose", "tuned") for m in MODES)
    + tuple((base, "both") for base in ("c", "cpp", "rust", "gcc", "clang"))
)


class Native(spread.rk.Kernel):
    @property
    def backend(self):
        return "llvm"

    def generate(self):
        return power.lower(self.text, self.mode)


def maker(task, mode):
    if mode in MODES:
        return Native(spread.code(task, "llvm"), mode)
    if mode == "mask":
        return spread.rk.Kernel(near.masked(task), mode)
    return spread.maker(task, mode)


def case(task):
    base = near.case(task)
    kernels = {m: maker(task, m) for m in MODES + MANUAL}
    return spread.rk.Case(kernels, base.samples, PAIRS, base.verify)


class Study(spread.read_time.Reads):
    def replay(self, root):
        groups = super().replay(root)
        refs = {
            (r["case"], r["tool"], r["mode"]): r["obj"]
            for r in runtime.read(runtime.HERE / "near/builds.csv")
        }
        for r in runtime.read(root / "builds.csv"):
            mode = "fast" if r["mode"] == "llvm" else r["mode"]
            if mode in ("mask", "tuned", "goose", "fast"):
                assert r["obj"] == refs[r["case"], r["tool"], mode]
        return groups


def pct(x):
    return round(100 * (x - 1), 2)


def describe(groups, order):
    print("pairs", sum(map(len, groups.values())))
    for condition in (True, False):
        for a, b in sorted({k[-2:] for k in groups}):
            selected = {
                k: v
                for k, v in groups.items()
                if k[-2:] == (a, b) and order(k[2]) == condition
            }
            changes = [ratios(v) for v in selected.values()]
            med = [s[0] for s in changes]
            print(
                "center" if condition else "other",
                a,
                b,
                *(pct(f(med)) for f in (min, median, max)),
                sum(x <= 0.95 for x in med),
                sum(x <= 1.1 for x in med),
                sum(max(s) < 1 for s in changes),
                len(med),
            )
            if a == b:
                for k, v in selected.items():
                    ratio = ratios(v)[0]
                    if abs(ratio - 1) > 0.05:
                        print("noise", k, pct(ratio))


def center(order):
    return int(order) in near.CENTERS


def gate(groups):
    describe(groups, center)
    keys = [k[:3] for k in groups if k[-2:] == ("llvm", "llvm")]
    for mode in CANDIDATES:
        passed = 0
        for key in sorted(keys):
            base, manual, goose = [
                ratios(groups[key + (m, mode)])[0] for m in ("llvm", "mask", "goose")
            ]
            peak = max(r[4] for r in groups[key + ("llvm", mode)])
            ok = (
                base <= 0.95 if mode == "proof" else (base <= 0.80 and manual <= 1.10)
            ) and peak <= 32768
            if center(key[-1]) or mode == "proof":
                passed += int(ok)
            print(
                "point", *key, mode, pct(base), pct(manual), pct(goose), peak, int(ok)
            )
        print("passed", mode, passed)


if __name__ == "__main__":
    study = Study({task: case(task) for task in TASKS}, 201313, 32, spread.rk.DRIVER)
    runtime.cli(study, runtime.HERE / "power", gate)
