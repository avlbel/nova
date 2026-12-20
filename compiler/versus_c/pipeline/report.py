"""Prespecified gates and descriptive costs across distinct builds."""

from collections import Counter
from pathlib import Path
from statistics import median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from versus_c.pipeline import measure, stages
from versus_c.pipeline.inputs import HERE, TASKS, ORDERS
from versus_c.calls.measure import read


def part(rows):
    assert len(rows) % 2 == 0
    half = len(rows) // 2
    return (
        rows,
        rows[:half],
        rows[half:],
        [r for r in rows if r[2]],
        [r for r in rows if not r[2]],
    )


def ratios(rows):
    return [median(y / x for x, y, *_ in section) for section in part(rows)]


def band(ratios):
    return f"{100 * (min(ratios) - 1):+.2f}…{100 * (max(ratios) - 1):+.2f}"


def sizes(folder):
    builds = read(folder / "builds.csv")
    print(folder.name, "mode build ms file bytes")
    for mode in sorted({r["mode"] for r in builds}):
        rows = [r for r in builds if r["mode"] == mode]
        t = [int(r["ns"]) / 1e6 for r in rows]
        b = [int(r["size"]) for r in rows]
        print(mode, round(min(t), 2), round(max(t), 2), min(b), max(b))


def costs(study, groups, case, tool, mode):
    result = []
    for order in ORDERS:
        rows = groups[case, tool, order, "c", mode]
        passes = study.cases[case].samples[order][2]
        result.append(median(r[1] for r in rows) / passes / 1000)
    return result


def gate(groups, case, tool, mode="narrow"):
    vs_c = [groups[case, tool, o, "c", mode] for o in ORDERS]
    vs_base = [groups[case, tool, o, "base", mode] for o in ORDERS]
    paid = max(ratios(r)[0] for r in vs_c) <= 1.10
    no_regression = max(ratios(r)[0] for r in vs_base) <= 1.10
    memory = max(v[4] for rows in vs_c + vs_base for v in rows) <= 32768
    return paid, memory, no_regression


def compare(study, groups, case, tool, mode="narrow"):
    values = [ratios(groups[case, tool, o, "base", mode]) for o in ORDERS]
    gain = max(v[0] for v in values) <= 0.90 and max(max(v[1:]) for v in values) < 1
    print(case, tool, "C memory no-regression", *gate(groups, case, tool, mode), "gain", gain)
    for a, b in study.cases[case].pairs:
        v = [ratios(groups[case, tool, o, a, b]) for o in ORDERS]
        print(a, b, band([r[0] for r in v]), band([x for r in v for x in r[1:]]))
    return gain


def load(study, folder):
    groups = study.replay(folder)
    sizes(folder)
    print(
        "pairs",
        sum(len(rows) for rows in groups.values()),
        "peak KiB",
        max(max(r[-2:]) for rows in groups.values() for r in rows),
    )
    return groups


def main():
    study = measure.suite()
    native = load(study, HERE / "native")
    second = stages.suite()
    parts = load(second, HERE / "stages")
    accepted, qualified, changed = [], [], []
    for task in TASKS:
        for tool in ("gcc", "clang"):
            gain = compare(study, native, task, tool)
            if task != "stock" and tool == "gcc":
                qualified.append(gain)
            accepted.append(all(gate(native, task, tool)))
            if gate(native, task, tool) != gate(parts, task + "_both", tool):
                changed.append((task, tool))
    print(
        "hypothesis", all(qualified), "joint", sum(accepted), "/", len(accepted), "changed", changed
    )
    print("stage estimates from separate comparisons, microseconds per batch, distinct order")
    expensive = []
    for task in TASKS:
        all_half = True
        for tool in ("gcc", "clang"):
            for mode in ("c", "staged", "base", "narrow"):
                series = [costs(second, parts, task + "_" + s, tool, mode) for s in stages.STAGES]
                fraction = [a / b for a, b in zip(series[0], series[-1])]
                print(
                    task,
                    tool,
                    mode,
                    *[round(v[1], 3) for v in series],
                    "supply/full %",
                    round(100 * min(fraction), 2),
                    round(100 * max(fraction), 2),
                )
                if mode == "narrow":
                    all_half &= min(fraction) > 0.5
            v = [ratios(parts[task + "_supply", tool, o, "c", "narrow"])[0] for o in ORDERS]
            print("supply vs C", band(v), "passed", max(v) <= 1.10)
            print("repeat full", gate(parts, task + "_both", tool))
        if all_half:
            expensive.append(task)
    print("more than half in all orders and both toolchains", expensive)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    main()
