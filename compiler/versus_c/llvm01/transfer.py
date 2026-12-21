"""Check unseen dividends without induction variables under the same ABI."""

from collections import defaultdict
from functools import partial
from random import Random
from pathlib import Path
from statistics import median
import sys

import loop_cost
import runtime
from kernels import render, edge_inputs, ORDERS, SIZES, ROUNDS
from loop_time import Word, EXTERNAL, BASES
from loops import TOP
from trials.repair.native import invoke
from versus_c.residue.kernels import TOOLCHAINS
from versus_c.residue.series import Case
from versus_c.pipeline.report import ratios, band
from versus_c.goose.series import summarize

SEED = 201297
CHOICES = ("llvm", "multiple")
TASKS = {
    "direct": "x % 11 == 0",
    "shift": "(x / 8 + 5) % 13 != 0",
    "affine": "(x % 65536 * 17 + 2) % 65537 == 0",
}
PAIRS = tuple(("c", m) for m in EXTERNAL + ("gcc", "clang")) + tuple(
    (a, b) for a in BASES + ("llvm",) for b in CHOICES
)


def hit(task, x):
    if task == "direct":
        return divmod(x, 11)[1] == 0
    if task == "shift":
        return (x >> 3) % 13 != 8
    assert task == "affine"
    return (x & 65535) == AFFINE


(AFFINE,) = tuple(i for i in range(65536) if not (17 * i + 2) % 65537)


def answer(task, x):
    return x % 53 + (7 if hit(task, x) else 1)


def program(task, mode):
    body = "    if " + TASKS[task] + " { return x % 53 + 7; }\n    return x % 53 + 1;"
    return Word(render(body, mode), mode)


def workload(task):
    def verify(exe, kernel):
        assert invoke(exe, [])[0] == []
        for start in range(0, 65536, 32768):
            xs = list(range(start, start + 32768))
            assert invoke(exe, xs)[0] == [answer(task, x) for x in xs]
        xs = edge_inputs()
        assert invoke(exe, xs)[0] == [answer(task, x) for x in xs]

    rng = Random(SEED)
    values = [
        0,
        1,
        10,
        11,
        12,
        63,
        64,
        71,
        72,
        AFFINE - 1,
        AFFINE,
        AFFINE + 1,
        TOP - 65535 + AFFINE,
        TOP - 1,
        TOP,
    ]
    values.extend(rng.getrandbits(64) for _ in range(31 - len(values)))
    samples = {}
    for n, reps in zip(SIZES, (65536, 2048, 256), strict=True):
        cycle = [values[i % 31] for i in range(n)]
        shuffle = cycle.copy()
        rng.shuffle(shuffle)
        for label, xs in zip(ORDERS, (cycle, shuffle, sorted(cycle)), strict=True):
            assert set(hit(task, x) for x in xs) == {False, True}
            samples[f"{n}-{label}"] = xs, [answer(task, x) for x in xs], reps
    kernels = {m: program(task, m) for m in EXTERNAL + ("gcc", "clang") + CHOICES}
    return Case(kernels, samples, PAIRS, verify)


def report(groups):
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
    for mode in CHOICES:
        for task in TASKS:
            passed = 0
            values = []
            for tool in TOOLCHAINS:
                for n in SIZES:
                    rows = [
                        groups[task, tool, f"{n}-{label}", a, mode]
                        for a in BASES
                        for label in ORDERS
                    ]
                    worst = max(ratios(g)[0] for g in rows)
                    peak = max(row[4] for g in rows for row in g)
                    passed += worst <= 1.10 and peak <= 32768
                    values.extend(
                        ratios(groups[task, tool, f"{n}-{label}", "llvm", mode])[0]
                        for label in ORDERS
                    )
            print(
                task, mode, passed, band(values), round(100 * (median(values) - 1), 2)
            )


def costs():
    root = runtime.HERE / "transfer"
    old = runtime.read(root / "builds.csv")
    refs = {
        (r["case"], r["mode"]): r["obj"]
        for r in old
        if r["tool"] == "gcc" and r["mode"] in CHOICES
    }
    assert len(refs) == len(TASKS) * 2
    for task in TASKS:
        ab = [
            r
            for r in old
            if r["case"] == task and r["tool"] == "gcc" and r["mode"] in CHOICES
        ]
        print(
            task,
            "equal",
            *[ab[0][k] == ab[1][k] for k in ("obj", "assembly", "binary")],
        )
    plans = partial(loop_cost.schedule, TASKS, CHOICES, 201298)
    if len(sys.argv) == 3:
        file = Path(sys.argv[2])
        loop_cost.collect(file, refs, maker=program, plans=plans)
    else:
        file = runtime.HERE / "transfer_cost.csv"
    groups = defaultdict(list)
    sizes = {}
    for plan, row in zip(plans(), runtime.read(file), strict=True):
        assert all(row[k] == str(v) for k, v in plan.items())
        task, mode = plan["task"], plan["mode"]
        for side, choice in (("a", "llvm"), ("b", mode)):
            key = (task, choice)
            assert row["obj_" + side] == refs[key]
            size = int(row["text_" + side])
            assert size > 0 and sizes.setdefault(key, size) == size
            assert 0 < int(row["front_" + side]) < int(row["total_" + side])
        groups[task, mode].append(
            (int(row["total_a"]) / 1e6, int(row["total_b"]) / 1e6, plan["flip"])
        )
    for (task, mode), rows in sorted(groups.items()):
        print(task, mode, sizes[task, "llvm"], sizes[task, mode], summarize(rows))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    if len(sys.argv) in (2, 3) and sys.argv[1] == "--cost":
        costs()
    else:
        study = runtime.Scalar(
            {task: workload(task) for task in TASKS}, SEED, ROUNDS, runtime.driver()
        )
        runtime.cli(study, runtime.HERE / "transfer", report)
