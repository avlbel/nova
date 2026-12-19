"""Separate cost of retrieving information from success on the hidden tasks."""

from pathlib import Path
from statistics import median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from trials.weave.case import DATA, METHODS, KEYS, SPECIAL
from trials.weave.score import sessions, tables


def opened(m, log):
    keys = set()
    for event in log:
        if event["status"] == "first":
            break
        if event["status"] == "read" and event["args"][1] == m:
            keys.update(event["args"][2:])
    return int(set(SPECIAL[m]) <= keys), len((keys & set(KEYS[m])) - set(SPECIAL[m]))


def report():
    logs, _ = sessions()
    costs, matches = tables()
    print(
        "arm all_special ordinary search read reports quiz paid_s total_by_block correct_by_block"
    )
    for mode in METHODS:
        rows = [r for r in costs if r["arm"] == mode]
        pairs = [opened(m, logs[r["seat"]]) for r in rows for m in DATA]
        correct = [sum(matches[r["seat"], m, "final"][1] for m in DATA) for r in rows]
        print(
            mode,
            sum(a for a, _ in pairs),
            sum(b for _, b in pairs),
            *(sum(int(r[k]) for r in rows) for k in ("search", "reading", "reports", "quiz")),
            round(median(int(r["prep_ns"]) + int(r["total_ns"]) for r in rows) / 1e9, 3),
            [int(r["total"]) for r in rows],
            correct,
        )


if __name__ == "__main__":
    report()
