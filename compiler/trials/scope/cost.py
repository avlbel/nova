"""Observed evidence retrieval and a separate model of unpriced command overhead."""

from collections import Counter
import contextlib
import io
from pathlib import Path
from statistics import median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from trials.pick.measure import replay
from trials.repair.score import eligible
from trials.scope.case import DATA, HERE, METHODS, NAMES, SPECIAL
from trials.scope.measure import OPTIONS
from trials.scope.play import lookup
from trials.scope.score import sessions, tables


def evidence(m, log):
    """Stop at the first submission. Source access has no bearing on the grade."""
    opened, searches = set(), []
    ordinary = set(NAMES[m].split()) - set(SPECIAL[m])
    for event in log:
        if event["status"] == "first":
            break
        if event["status"] not in ("read", "find") or event["args"][1] != m:
            continue
        keys = event["args"][2:]
        if event["status"] == "read":
            opened.update(keys)
        else:
            searches.append(set(lookup(m, "find", keys).split()))
    return dict(
        complete=int(set(SPECIAL[m]) <= opened),
        ordinary=len(opened & ordinary),
        queries=len(searches),
        exact=int(ordinary in searches),
    )


def prices(costs, owners, stats, *, drop=None, contract=False, no_quiz=False, output=1):
    """Return intercept and slope of cost per qualifying module for each arm."""
    result = {}
    for arm in METHODS:
        rows = [r for r in costs if r["arm"] == arm and int(r["block"]) != drop]
        qualified = base = commands = 0
        for r in rows:
            s = r["seat"]
            if output != 1 and no_quiz:
                raise ValueError("the quiz correction aggregates both token directions")
            base += int(r["received"]) + output * int(r["sent"])
            if contract:
                base += int(r["spec"])
            if no_quiz:
                base -= int(r["quiz"])
            commands += int(r["commands"])
            for m in DATA:
                key = owners.get((s, m))
                if key:
                    qualified += eligible(True, stats[key], 1.10)
        result[arm] = (base, commands, qualified)
    return result


def crossing(rows):
    a, b, n = rows["tests"]
    x, y, k = rows["fold"]
    if not n or not k or b * k == y * n:
        return None
    v = (x * n - a * k) / (b * k - y * n)
    return v if v >= 0 else None


def report():
    logs, _ = sessions()
    costs, _ = tables()
    with contextlib.redirect_stdout(io.StringIO()):
        owners, stats = replay(HERE / "native", **OPTIONS)
    for arm in METHODS:
        rows = [r for r in costs if r["arm"] == arm]
        counts = Counter()
        for r in rows:
            for m in DATA:
                counts.update(evidence(m, logs[r["seat"]]))
        print(arm, "before first", dict(counts))
        print(
            "all",
            {
                k: sum(int(r[k]) for r in rows)
                for k in ("commands", "reading", "search", "reports", "quiz", "spec")
            },
        )
        print(
            "medians incl. initial response, seconds",
            *[
                round(median((int(r["prep_ns"]) + int(r[k])) / 1e9 for r in rows), 3)
                for k in ("first_ns", "total_ns")
            ],
        )
    for params in ({}, {"no_quiz": True}, {"contract": True}, {"output": 2}, {"output": 4}):
        rows = prices(costs, owners, stats, **params)
        print(params, "tokens, commands, qualified", rows)
        print(
            "crossing tests/fold, then leave-one-block-out",
            *[
                round(v, 3) if v is not None else "undefined"
                for v in [crossing(rows)]
                + [crossing(prices(costs, owners, stats, drop=k, **params)) for k in range(6)]
            ],
        )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    report()
