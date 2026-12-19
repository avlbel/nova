"""Prespecified comparisons. One randomized seat per method within each wave."""

from collections import Counter
from itertools import combinations
from math import comb
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from trials.blind import oracle
from trials.blind.case import SEATS, TASKS, ARMS, HERE
from trials.blind.measure import metrics, passed, suite
from trials.blind.score import tables, aggregate
from versus_c.calls.measure import read


def pairs(ok, left, right):
    waves = {}
    for s, (_, wave, m, arm) in SEATS.items():
        row = waves.setdefault(wave, {})
        assert arm not in row
        row[arm] = int((s, "final") in ok)
    assert all(set(w) == set(ARMS) for w in waves.values())
    differences = [r[right] - r[left] for r in waves.values()]
    n = sum(map(abs, differences))
    delta = sum(differences)
    extreme = sum(comb(n, k) for k in range(n + 1) if abs(n - 2 * k) >= abs(delta))
    p = extreme / 2**n
    return dict(delta=delta, discordant=n, p=p, adjusted=min(1.0, p * 3))


def results(run):
    study, owners = suite(oracle, run)
    stats = metrics(study, HERE / run, False)
    return {tool: passed(owners, stats, tool) for tool in ("gcc", "clang")}


def contrasts(ok, rows):
    for left, right in combinations(ARMS, 2):

        def wins(**options):
            values = aggregate(ok, rows=rows, **options)
            a, b = values[left], values[right]
            if not (a["passed"] and b["passed"]):
                return "undefined"
            return (
                "both"
                if (
                    b["passed"] > a["passed"]
                    and b["total"] * a["passed"] < a["total"] * b["passed"]
                )
                else "no"
            )

        print(right, "vs", left, pairs(ok, left, right), wins())
        print("omit one task", {m: wins(exclude=m) for m in TASKS})
        print("omit one wave", dict(Counter(wins(omit=w) for w in range(24))))


def show(ok, rows):
    for m in (None, *TASKS):
        for arm, r in aggregate(ok, include=m, rows=rows).items():
            print(
                m or "all",
                arm,
                *[r[k] for k in ("total", "first", "passed", "gained", "lost", "cost")],
            )
    for arm in ARMS:
        variants = [aggregate(ok, omit=i, rows=rows)[arm] for i in range(24)]
        amounts = [r["cost"] for r in variants if r["cost"] is not None]
        print(
            arm,
            "omit wave: successes",
            sorted({r["passed"] for r in variants}),
            "costs",
            (min(amounts), max(amounts)) if amounts else None,
            "undefined",
            24 - len(amounts),
        )
    contrasts(ok, rows)


def main():
    rows, grades = tables()
    checks = read(HERE / "checks.csv")
    print("first/last occurrences and correct, exact distinct texts")
    for m in TASKS:
        for stage in ("first", "final"):
            selected = [
                (code, ok)
                for (s, k), (code, ok) in grades.items()
                if SEATS[s][2] == m and k == stage
            ]
            print(
                m,
                stage,
                len(selected),
                sum(ok for _, ok in selected),
                len({code for code, ok in selected if ok}),
            )
    print(
        "distinct successful texts by task across stages",
        {
            m: len({code for (s, k), (code, ok) in grades.items() if ok and SEATS[s][2] == m})
            for m in TASKS
        },
    )
    for r in checks:
        if r["status"] != "ok" or (r["stage"] == "final" and r["coverage"] != "1"):
            print("review", r)
    runs = {}
    for run in ("native", "repeat"):
        runs[run] = results(run)
        print(run, "task arm tokens first final gained lost cost")
        show(runs[run]["gcc"], rows)
        for tool in runs[run]:
            print(tool, "wave", *ARMS)
            for w in range(24):
                seats = {a: s for s, (_, i, m, a) in SEATS.items() if i == w}
                print(
                    w,
                    SEATS[seats[ARMS[0]]][2],
                    *[
                        "".join(
                            str(int((seats[a], k) in runs[run][tool])) for k in ("first", "final")
                        )
                        for a in ARMS
                    ],
                )
    for tool in runs["native"]:
        print(tool, "changed in repeat", sorted(runs["native"][tool] ^ runs["repeat"][tool]))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    main()
