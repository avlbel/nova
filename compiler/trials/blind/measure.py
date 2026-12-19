"""Randomized paired measurements for admission, frozen submissions and a fresh repeat."""

import argparse
from functools import partial
from pathlib import Path
from random import Random
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from impact.why.measure import LOOP, reference
from trials.blind.case import TASKS, HERE, LIMIT, SEATS, module
from trials.hints.measure import Kernel, ORDERS, metrics, qualifies
from trials.pick.programs import REFS
from trials.repair.native import invoke
from versus_c.residue.kernels import traps
from versus_c.residue.series import Case, Study

RUNS = {"admission": (191281, 36), "native": (191282, 60), "repeat": (191283, 60)}


def manual(oracle, m, mode):
    if m != "D":
        return reference(m, mode, oracle.FORMULA[m])
    assert mode in ("c", "cpp")
    src = reference(m, mode, "x + 4096")
    guard = 'if(x>SIZE_MAX-4096){fputs("2:8: Nova trap: overflow\\n",stderr);abort();}'
    assert src.count("dst[i]=") == 1
    return "#include <stdint.h>\n#include <stdlib.h>\n#include <stdio.h>\n" + src.replace(
        "dst[i]=", guard + "\n        dst[i]="
    )


def vectors(oracle, m, rng, repeat):
    top = oracle.VALID if m == "D" else oracle.MAXIMA[m]
    cut = oracle.HOTS[m]
    forced = {0, 1, 7, 8, 23, 24, 25, 511, 512, 513, cut - 1, cut, cut + 1, top - 1, top}
    if m == "D":
        forced.update([2**k + d for k in (15, 16, 32, 63) for d in (-1, 0, 1)])
    values = set(forced)
    if repeat:
        while len(values) < 4096:
            values.add(rng.randrange(top + 1))
    else:
        # Stratify the regular sample over the full successful interval.
        for i in rng.sample(range(4096), 4096):
            if len(values) >= 4096:
                break
            values.add(rng.randrange(i * (top + 1) // 4096, (i + 1) * (top + 1) // 4096))
        while len(values) < 4096:
            values.add(rng.randrange(top + 1))
    assert len(values) == 4096 and max(values) == top and forced <= values
    xs = sorted(values)
    parts = [rng.sample(xs, len(xs)) for _ in range(8)]
    all_values = sum(parts, [])
    return dict(zip(ORDERS, (parts[0] * 8, all_values, sorted(all_values)), strict=True))


def verify(oracle, m, exe, kernel):
    last = oracle.MAXIMA[m]
    tests = [[], [0], [1], [last], [7, 8, 23, 24, 25, 511, 512, 513]]
    for i in range(0, last + 1, 32768):
        tests.append(list(range(i, min(last + 1, i + 32768))))
    if m == "D":
        tests.append([2**32 - 1, 2**32, 2**63, oracle.VALID - 1, oracle.VALID])
        for bad in ([LIMIT], [oracle.VALID + 1], [0, oracle.VALID, LIMIT], [LIMIT, 0]):
            traps(exe, bad, "2:8")
    for xs in tests:
        assert invoke(exe, xs)[0] == [oracle.expected(m, x) for x in xs]


def suite(oracle, run):
    seed, rounds = RUNS[run]
    rng = Random(seed)
    if run != "admission":
        from trials.blind.score import tables

        _, grades = tables()
    cases, owners = {}, {}
    for m in TASKS:
        modes = REFS if run == "native" else ("c",)
        if m == "D" and run == "native":
            modes = ("c", "cpp")
        kernels = {key: Kernel(manual(oracle, m, key), key) for key in modes}
        if run == "admission":
            names = {oracle.FIXED[m]: "nova_fixed", oracle.WIDE[m]: "nova_wide"}
        else:
            names = {}
            for stage in ("first", "final"):
                for s, (_, _, task, _) in SEATS.items():
                    if m != task:
                        continue
                    code, valid = grades[s, stage]
                    if valid:
                        owners[s, stage] = names.setdefault(code, "nova_" + s + "_" + stage)
        for code, key in names.items():
            kernels[key] = Kernel(module(m, code) + LOOP, key)
        choices = vectors(oracle, m, rng, run == "repeat")
        samples = {k: (xs, [oracle.expected(m, x) for x in xs], 8192) for k, xs in choices.items()}
        cases[m] = Case(
            kernels, samples, tuple(("c", k) for k in kernels), partial(verify, oracle, m)
        )
    return Study(cases, seed, rounds), owners


def passed(owners, stats, tool, limit=1.10):
    return {
        (s, stage)
        for (s, stage), key in owners.items()
        if qualifies(stats[SEATS[s][2], tool, key], limit)
    }


def result(study, owners, root, run):
    stats = metrics(study, root)
    if run == "admission":
        assert all(qualifies(stats[m, "gcc", "nova_fixed"], 1.10) for m in TASKS), "stop enrollment"
        print("admitted", *TASKS)
    else:
        from trials.blind.score import aggregate

        for tool in ("gcc", "clang"):
            for threshold in (1.05, 1.10, 1.20):
                accepted = passed(owners, stats, tool, threshold)
                print(
                    tool,
                    threshold,
                    [
                        (a, r["first"], r["passed"], r["cost"])
                        for a, r in aggregate(accepted).items()
                    ],
                )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("run", choices=RUNS)
    p.add_argument("--private", type=Path)
    g = p.add_mutually_exclusive_group()
    g.add_argument("--new", type=Path)
    g.add_argument("--sanitize", action="store_true")
    g.add_argument("--detail", action="store_true")
    g.add_argument("--check", action="store_true")
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    if args.private:
        if args.run != "admission":
            p.error("private oracle only for admission")
        sys.path.insert(0, str(args.private))
        import oracle
    else:
        from trials.blind import oracle
    study, owners = suite(oracle, args.run)
    root = args.new or HERE / args.run
    if args.sanitize or args.check or args.new:
        if args.new and root.exists():
            p.error("use an unused directory")
        with tempfile.TemporaryDirectory() as work:
            paths, builds = study.prepare(Path(work), args.sanitize)
            if args.new:
                study.run(root, paths, builds)
    if args.detail:
        study.report(root)
    elif not (args.sanitize or args.check):
        result(study, owners, root, args.run)
