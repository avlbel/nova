"""Paired timings for distinct successful edits using the same classification driver as #91."""

import argparse
from functools import partial
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from trials.pick import measure as baseline
from trials.pick import programs
from trials.scope.case import DATA, HERE, METHODS, SEATS, module, parse
from trials.scope.oracle import manual, level
from trials.scope.score import coverage, sessions, tables

SEED = 191227
source = partial(programs.source, data=DATA, manual=manual, parse=parse, module=module)
final_programs = partial(
    programs.final_programs, data=DATA, seats=SEATS, tables=tables, parse=parse
)
OPTIONS = dict(seed=SEED, modules=DATA, level=level, final_programs=final_programs, source=source)


def outcomes(costs, owners, stats, limit=1.10, exclude=None, contracts="none", remove_quiz=False):
    if remove_quiz:
        costs = [dict(r, total=int(r["total"]) - int(r["quiz"])) for r in costs]
    _, sealed = sessions()
    price = sum(c["spec"] for c in sealed["costs"].values())
    return baseline.outcomes(
        costs,
        owners,
        stats,
        limit,
        exclude,
        contracts,
        methods=METHODS,
        modules=DATA,
        price_all=price,
    )


def win(rows, exclude=None):
    by_arm = {r["arm"]: r for r in rows}
    fold = by_arm["fold"]
    return coverage("fold", exclude) >= coverage("full", exclude) and all(
        r["per"] is not None
        and fold["per"] is not None
        and fold["per"] < r["per"]
        and fold["qualified"] >= r["qualified"]
        and fold["correct"] >= r["correct"]
        for arm, r in by_arm.items()
        if arm != "fold"
    )


def report(root):
    owners, stats = baseline.replay(root, **OPTIONS)
    costs, _ = tables()
    print("limit contract quiz arm total correct qualified complete tokens_per_qualified")
    for threshold in (1.10, 1.25):
        for price in ("none", "used", "all"):
            for remove in (False, True):
                rows = outcomes(costs, owners, stats, threshold, None, price, remove)
                for r in rows:
                    print(threshold, price, not remove, *r.values())
                dropped = [
                    win(outcomes(costs, owners, stats, threshold, k, price, remove), k)
                    for k in range(6)
                ]
                print("fold wins", win(rows), "drops", sum(dropped), "/6")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    a = p.add_mutually_exclusive_group()
    a.add_argument("--run", type=Path)
    a.add_argument("--sanitize", action="store_true")
    a.add_argument("--check", action="store_true")
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    if args.run or args.check or args.sanitize:
        with tempfile.TemporaryDirectory() as tmp:
            baseline.collect(Path(tmp), args.run, args.sanitize, **OPTIONS)
    if not (args.sanitize or args.check):
        report(args.run or HERE / "native")
