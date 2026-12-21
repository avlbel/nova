"""Descriptive break-even only. Two independent experiments, no linked builds."""

from collections import defaultdict
from csv import DictReader
from fractions import Fraction
from math import ceil
from pathlib import Path
from statistics import median


def rows(path):
    with path.open(newline="") as stream:
        yield from DictReader(stream)


def estimate(root, cost, mode):
    reps = {(r["case"], r["order"]): int(r["reps"]) for r in rows(root / "inputs.csv")}
    price, savings = defaultdict(list), defaultdict(list)
    for r in rows(cost):
        if r["mode"] == mode:
            price[r["task"]].append(int(r["total_b"]) - int(r["total_a"]))
    for r in rows(root / "timing.csv"):
        if (r["a"], r["b"]) == ("llvm", mode):
            key = r["case"], r["tool"], r["order"]
            savings[key].append(int(r["ns_a"]) - int(r["ns_b"]))
    assert price and savings
    for (task, tool, order), ns in sorted(savings.items()):
        assert len(price[task]) == len(ns) == 32
        extra = Fraction(median(price[task]))
        saved = Fraction(median(ns)) / reps[task, order]
        calls = ceil(max(0, extra) / saved) if saved > 0 else None
        yield task, tool, order, float(extra) / 1e6, float(saved), calls


if __name__ == "__main__":
    here = Path(__file__).parent
    print("task tool order extra_ms saved_ns calls")
    for record in estimate(here / "acc", here / "acc_cost.csv", "guard"):
        print(*record)
