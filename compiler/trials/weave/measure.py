"""Pair exact successful modules with C. Keep both source forms distinct."""

import argparse
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from trials.pick import measure as baseline
from trials.pick import programs
from trials.weave.case import DATA, HERE, METHODS, SEATS, module
from trials.weave.oracle import manual, level, FIXED
from trials.weave.score import sessions, tables

SEED = 191229


def final_programs():
    _, matches = tables()
    names, apps, owners = {}, {}, {}
    for m in DATA:
        for mode in programs.REFS:
            apps[mode + "_" + m] = (m, mode, "")
        for seat, (_, _, arm) in SEATS.items():
            code, ok = matches[seat, m, "final"]
            if ok:
                form = arm.split("_")[0]
                name = names.setdefault((m, form, code), "nova_" + m + "_" + seat)
                apps[name] = (m, "nova", (form, code))
                owners[seat, m] = name
    return apps, owners


def source(m, mode, code):
    if mode == "nova":
        return (
            module(m, *code)
            + """fn classes(xs: &Array<usize>, dst: &mut Array<usize>) -> usize {
    var i: usize = 0
    while i < xs.len {
        dst[i] = rule(xs[i])
        i = i + 1
    }
    return i
}
"""
        )
    if mode in ("c", "cpp"):
        return programs.source(m, mode, code, manual=manual)

    # Keep the same FFI loops, replacing the whole function body.
    def reference(m, template):
        begin = template.index("    if x == 0")
        end = template.index("\n}", begin)
        ret = "" if mode == "rust" else "return "
        term = ";" if mode == "goose" else ""
        return template[:begin] + "    " + ret + FIXED[m] + term + template[end:]

    return programs.source(m, mode, code, manual=reference)


OPTIONS = dict(seed=SEED, modules=DATA, level=level, final_programs=final_programs, source=source)


def outcomes(
    costs, owners, stats, limit=1.10, exclude=None, contracts="none", remove_quiz=False, fee=0
):
    costs = [
        dict(
            r,
            total=int(r["total"])
            + fee * int(r["commands"])
            - (int(r["quiz"]) if remove_quiz else 0),
        )
        for r in costs
    ]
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


def win(rows):
    by_arm = {r["arm"]: r for r in rows}
    if any(by_arm[k]["per"] is None for k in METHODS):
        return False
    a, b, c, d = (by_arm[k] for k in ("plain_tests", "plain_fold", "mixed_tests", "mixed_fold"))
    return (
        d["correct"] >= c["correct"]
        and d["qualified"] >= c["qualified"]
        and d["per"] < c["per"]
        and d["per"] * a["per"] < b["per"] * c["per"]
    )


def report(root):
    owners, stats = baseline.replay(root, **OPTIONS)
    costs, _ = tables()
    print("limit contract quiz fee arm total correct qualified complete tokens_per_qualified")
    for threshold in (1.10, 1.25):
        for price, remove, fee in (
            ("none", False, 0),
            ("used", False, 0),
            ("all", False, 0),
            ("none", True, 0),
            ("none", False, 40),
            ("none", False, 100),
        ):

            def group(k):
                return outcomes(costs, owners, stats, threshold, k, price, remove, fee)

            rows = group(None)
            for r in rows:
                print(threshold, price, not remove, fee, *r.values())
            dropped = [win(group(k)) for k in range(4)]
            print("fold wins", win(rows), "drops", sum(dropped), "/4")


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
