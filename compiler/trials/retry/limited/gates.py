"""Recompute the cost and performance gates directly from their separate measurements."""
from argparse import ArgumentParser
from itertools import product
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from build_cost import CC, LEVELS, TASKS
import build_report
import speed


def verdict(build, rows):
    assert set(build) == {"-".join(k) for k in product(TASKS, CC, LEVELS)}
    runtime = {}
    for r in rows:
        k = r["task"], r["name"]
        assert k not in runtime
        runtime[k] = r["rss"] and all(r[field] == 0 for field in
                                     ("controls", "above", "above_half", "oversize"))
    assert set(runtime) == set(product(TASKS, speed.ALL[3:]))
    return {n: all(runtime[t,n] and build["-".join((t,cc,n))][field]
                   for t, cc, field in product(TASKS, CC, ("build","size")))
            for n in LEVELS}


def evaluate(checks, runs, timings):
    with TemporaryDirectory() as work:
        cost = json.loads(build_report.process(checks, runs, Path(work)/"cost"))
        rows = speed.report(checks, timings, Path(work)/"time")
        return verdict(cost, rows)


if __name__ == "__main__":
    p = ArgumentParser()
    for arg in ("checks", "runs", "timings"):
        p.add_argument(arg, type=Path)
    opt = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    print(json.dumps(evaluate(opt.checks, opt.runs, opt.timings), sort_keys=True))
