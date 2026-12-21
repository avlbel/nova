"""Evaluate the interaction of bounded sums with constant divisibility."""

from statistics import median

import runtime
from kernels import (
    Kernel,
    ORDERS,
    SIZES,
    ROUNDS,
    TASKS,
    render,
    case,
    model,
    edge_inputs,
)
from loops import CHOICES, lower
from trials.repair.native import invoke
from versus_c.residue.kernels import TOOLCHAINS
from versus_c.residue.series import Case
from versus_c.pipeline.report import ratios, band

SEED = 201293
EXTERNAL = ("c", "cpp", "rust", "goose")
BASES = ("c", "gcc", "clang")
PAIRS = (
    tuple(("c", m) for m in EXTERNAL + ("gcc", "clang"))
    + tuple((a, b) for a in BASES + ("llvm",) for b in CHOICES)
    + (("sum", "both"), ("multiple", "both"))
)
BODIES = {
    "steps": TASKS["steps"],
    "quota": """    let n = x % 127;
    var total: usize = 1;
    var i: usize = 0;
    while i < n {
        i = i + 1;
        if i % 5 != 0 { total = total + i; }
    }
    return total;""",
    "window": """    let n = x / 127 % 91;
    let stop = x % 127;
    var total: usize = 7;
    var i: usize = 0;
    while i < n {
        i = i + 1;
        if i > stop { return total; }
        if i % 7 == 0 { continue; }
        total = total + i;
    }
    return total;""",
}


def oracle(task, x):
    if task == "steps":
        return model(task, x)
    if task == "quota":
        return 1 + sum(i for i in range(1, 1 + x % 127) if i % 5)
    assert task == "window"
    last = min(x % 127, (x // 127) % 91)
    return 7 + sum(i for i in range(1, 1 + last) if i % 7)


class Word(Kernel):
    @property
    def backend(self):
        return "llvm" if self.mode in CHOICES else self.mode

    def generate(self):
        if self.backend == "llvm":
            return lower(self.text, self.mode)
        return super().generate()


def program(task, mode):
    return Word(render(BODIES[task], mode), mode)


def workload(task):
    def verify(exe, kernel):
        assert invoke(exe, [])[0] == []
        # Cover the full period of each formula, plus edges and full words.
        xs = (
            list(range({"steps": 4096, "quota": 127, "window": 91 * 127}[task]))
            + edge_inputs()
        )
        assert invoke(exe, xs)[0] == [oracle(task, x) for x in xs]

    samples = {}
    for key, (xs, _, reps) in case("steps").samples.items():
        samples[key] = (xs, [oracle(task, x) for x in xs], reps)
    kernels = {m: program(task, m) for m in EXTERNAL + ("gcc", "clang") + CHOICES}
    return Case(kernels, samples, PAIRS, verify)


def verdict(groups):
    print("pairs", sum(map(len, groups.values())))
    for a, b in PAIRS:
        rows = [ratios(g)[0] for (*_, x, y), g in groups.items() if (x, y) == (a, b)]
        print(
            a,
            b,
            band(rows),
            f"{(median(rows) - 1) * 100:+.2f}",
            sum(abs(r - 1) > 0.05 for r in rows),
            sum(r <= 1.10 for r in rows),
        )
    passed = {}
    for mode in CHOICES:
        good = set()
        wins = []
        for task in BODIES:
            for tool in TOOLCHAINS:
                for n in SIZES:
                    key = task, tool, n
                    comparisons = BASES if mode == "llvm" else BASES + ("llvm",)

                    def data(a):
                        return [
                            groups[task, tool, f"{n}-{label}", a, mode]
                            for label in ORDERS
                        ]

                    worst = [max(ratios(g)[0] for g in data(a)) for a in comparisons]
                    peak = max(
                        row[4] for a in comparisons for g in data(a) for row in g
                    )
                    if max(worst) <= 1.10 and peak <= 32768:
                        good.add(key)
                    parts = [
                        median(col)
                        for col in zip(*(ratios(g) for g in data("llvm")), strict=True)
                    ]
                    if task == "steps" and n != 31:
                        wins.append(parts[0] <= 0.95 and max(parts[1:3]) < 1)
                    print(
                        "group",
                        mode,
                        *key,
                        int(key in good),
                        peak,
                        *(round((r - 1) * 100, 2) for r in (*parts, *worst)),
                    )
        passed[mode] = good
        lost = passed["llvm"] - good
        print(
            "gate",
            mode,
            len(good),
            len(lost),
            sum(wins),
            len(good) > len(passed["llvm"]) and not lost and all(wins),
        )


if __name__ == "__main__":
    study = runtime.Scalar(
        {task: workload(task) for task in BODIES}, SEED, ROUNDS, runtime.driver()
    )
    runtime.cli(study, runtime.HERE / "loops", verdict)
