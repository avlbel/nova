"""Show the preregistered gates, including reversals on half-runs or run order."""

from pathlib import Path
from statistics import median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from versus_c.call_range import measure, transfer, raw
from versus_c.call_range.measure import HERE
from versus_c.calls.measure import read


def summary(rows):
    x = [b / a for a, b, *_ in rows]
    half = len(x) // 2
    ab = [r for r, v in zip(x, rows) if not v[2]]
    ba = [r for r, v in zip(x, rows) if v[2]]
    return median(x), max(median(v) for v in (x[:half], x[half:], ab, ba))


def report(study, folder, primary):
    groups = study.replay(HERE / folder)
    print(folder, "pairs", sum(map(len, groups.values())))
    builds = read(HERE / folder / "builds.csv")
    for mode in sorted({r["mode"] for r in builds}):
        rows = [r for r in builds if r["mode"] == mode]
        ms = [int(r["ns"]) / 1e6 for r in rows]
        size = [int(r["size"]) for r in rows]
        print(mode, "ms", round(min(ms), 2), round(max(ms), 2), "bytes", min(size), max(size))
    result = {k: summary(v) for k, v in groups.items()}
    peak = max(max(p, q) for rows in groups.values() for _, _, _, p, q in rows)
    passed = {k[:3] for k, v in result.items() if k[-2:] == ("c", primary) and v[0] <= 1.10}
    count = sum(k[-2:] == ("c", primary) for k in result)
    print("C gate", primary, len(passed), "/", count, "peak KiB", peak, "memory", peak <= 32768)
    return result, peak <= 32768 and count == len(passed)


def select(groups, a, b, *, tasks=None, tool=None, orders=None):
    return [
        v
        for (m, t, o, left, right), v in groups.items()
        if (left, right) == (a, b)
        and (tasks is None or m in tasks)
        and (tool is None or tool == t)
        and (orders is None or o in orders)
    ]


def wins(rows, ratio):
    assert rows
    return all(v <= ratio and sub < 1 for v, sub in rows)


def main():
    data, ok = report(measure.suite(), "native", "project")
    direct = select(data, "base", "project")
    assert len(direct) == 18
    print("initial", ok and max(v for v, _ in direct) < 1)
    data, ok = report(transfer.suite(), "transfer", "narrow")
    # The schedule times c32 first in the ratio denominator. Invert individual
    # pair ratios before taking the median when testing reduction from wide C.
    study = transfer.suite()
    groups = study.replay(HERE / "transfer")
    reverse = [
        summary([(y, x, f, q, p) for x, y, f, p, q in rows])[0]
        for (m, t, o, a, b), rows in groups.items()
        if (m, t, a, b) == ("ceil24", "gcc", "c", "wide_c")
    ]
    assert len(reverse) == 3
    print("C32 gain on ceil24", max(reverse) <= 0.90, "ratios", reverse)
    passed = set()
    for task in transfer.TASKS:
        values = select(data, "project", "narrow", tasks=[task], tool="gcc")
        assert len(values) == 3
        if wins(values, 0.90):
            passed.add(task)
    print("all tasks vs C32", ok, "GCC >=10% with stable sign", sorted(passed))
    print("direct gain", "ceil24" in passed and len(passed - {"ceil24", "align"}) >= 2)
    data, ok = report(raw.suite(), "raw", "block")
    direct = select(data, "base", "block")
    rare = select(data, "base", "block", orders=["low", "rare"])
    assert len(direct) == 30 and len(rare) == 12
    print("low and rare", max(v for v, _ in rare) <= 0.90, "stable sign", wins(rare, 0.90))
    print("general", ok and max(v for v, _ in direct) <= 1.10)
    for o in ("low", "rare", "spaced", "packed", "high"):
        for a, b in (("base", "block"), ("base", "whole"), ("c", "block"), ("hand_block", "block")):
            pairs = select(data, a, b, orders=[o])
            print(
                o,
                a,
                b,
                "min max max-subgroup %",
                *[
                    round(100 * (v - 1), 2)
                    for v in (
                        min(x for x, _ in pairs),
                        max(x for x, _ in pairs),
                        max(y for _, y in pairs),
                    )
                ],
            )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    main()
