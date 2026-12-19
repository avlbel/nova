"""New full-width kernels. The oracle selects individual bits without parsing the programs."""

from dataclasses import dataclass
from functools import partial
from pathlib import Path
from random import Random
from statistics import median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from nova01 import Compiler
from trials.fields.measure import ORDERS, qualifies
from trials.pick import programs
from trials.repair.native import invoke
from trials.weave.oracle import MANUAL
from versus_c.residue.kernels import TOOLCHAINS
from versus_c.residue.series import Case, Study
from versus_c.slices.lower import MAX, Experiment

HERE = Path(__file__).resolve().parent
TASKS = {
    "channels": ("x % 256 + x / 65536 % 256 * 65536", "x & 16711935"),
    "access": ("x % 2 + x / 4 % 4 * 4 + x / 32 % 4 * 32 + x / 256 % 2 * 256", "x & 365"),
    "tag": ("x % 4096 + x / 65536 * 65536", "x - (x & 61440)"),
}
MODES = (*programs.REFS, "base", "mask")
SEED = 191261


def wanted(task):
    if task == "channels":
        return tuple(i for i in range(32) if i // 8 in (0, 2))
    if task == "access":
        return tuple(i for i in range(9) if i % 3 != 1)
    if task == "tag":
        return tuple(i for i in range(64) if i not in range(12, 16))
    raise ValueError(task)


def oracle(task, xs):
    digits = wanted(task)
    return [sum(((x >> i) & 1) << i for i in digits) for x in xs]


def source(task, mode):
    expr, reference = TASKS[task]
    if mode in ("mask", "base"):
        return (
            f"fn rule(x: usize) -> usize {{ return {expr} }}\n"
            + """fn classes(xs: &Array<usize>, dst: &mut Array<usize>) -> usize {
    var i: usize = 0
    while i < xs.len {
        dst[i] = rule(xs[i])
        i = i + 1
    }
    return i
}
"""
        )

    def manual(m, template=MANUAL):
        if mode in ("cpp", "c"):
            return template.replace("FORMULA", reference)
        begin = template.index("    if x == 0")
        end = template.index("\n}", begin)
        ret = "" if mode == "rust" else "return "
        term = ";" if mode == "goose" else ""
        return template[:begin] + "    " + ret + reference + term + template[end:]

    return programs.source(task, mode, "", manual=manual)


@dataclass(frozen=True)
class Kernel:
    text: str
    mode: str
    task: str

    def generate(self):
        if self.mode not in ("mask", "base"):
            return self.text
        c = (Experiment if self.mode == "mask" else Compiler)(self.text)
        result = c.build(True) + programs.BRIDGE
        if self.mode == "mask":
            assert c.joins[-1].mask == oracle(self.task, [MAX])[0]
        return result


def vectors():
    boundaries = [0, MAX, 2**32 - 1, 2**32, MAX - 1]
    for i in range(64):
        boundaries.extend((1 << i, MAX ^ (1 << i)))
    rng = Random(SEED)
    values = boundaries + [rng.getrandbits(64) for _ in range(4096 - len(boundaries))]
    parts = [rng.sample(values, len(values)) for _ in range(8)]
    all_values = sum(parts, [])
    return dict(zip(ORDERS, (parts[0] * 8, all_values, sorted(all_values)), strict=True))


def verify(cases, exe, kernel):
    for xs, ys in cases:
        assert invoke(exe, xs)[0] == ys


def suite():
    data = vectors()
    cases = {}
    for task in TASKS:
        kernels = {mode: Kernel(source(task, mode), mode, task) for mode in MODES}
        samples = {order: (xs, oracle(task, xs), 4096) for order, xs in data.items()}
        pairs = tuple(("c", m) for m in MODES if m != "c") + (("base", "mask"),)
        checks = [
            (xs, oracle(task, xs))
            for xs in ([], [0], [MAX], list(range(32768)), list(range(32768, 65536)))
        ]
        cases[task] = Case(kernels, samples, pairs, partial(verify, checks))
    return Study(cases, SEED, 30)


def summary():
    rows = suite().replay(HERE / "transfer")
    for tool in TOOLCHAINS:
        for mode in MODES[1:]:
            for baseline in ("c", "base") if mode == "mask" else ("c",):
                ratios = []
                passed = 0
                for task in TASKS:
                    stats = {}
                    for order in ORDERS:
                        group = rows[task, tool, order, baseline, mode]
                        ratio = median(y / x for x, y, *_ in group)
                        ratios.append(ratio)
                        stats[order] = ratio, max(row[-1] for row in group)
                    passed += qualifies(stats, 1.10)
                print(
                    tool,
                    mode,
                    "vs",
                    baseline,
                    "min/median/max %",
                    *[round((op(ratios) - 1) * 100, 2) for op in (min, median, max)],
                    "within 110% and peak",
                    passed,
                    "fast/slow",
                    sum(r <= 0.95 for r in ratios),
                    sum(r > 1.05 for r in ratios),
                )


if __name__ == "__main__":
    if sys.argv[1:] == ["--summary"]:
        summary()
    else:
        suite().cli(HERE / "transfer")
