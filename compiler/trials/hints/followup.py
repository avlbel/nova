"""Separate first-to-final replicate. Never substitute these times for the registered outcome."""

import argparse
from itertools import combinations, product
from pathlib import Path
from statistics import median
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from trials.hints import oracle
from trials.hints.case import HERE, SEATS, ARMS, DATA, module
from trials.hints.score import tables
from trials.hints.measure import Kernel, inputs, build_suite, metrics, accepted, LOOP
from versus_c.residue.kernels import TOOLCHAINS
from versus_c.residue.series import Case, Study
from versus_c.calls.measure import read

SEED = 191269
STAGES = ("first", "final")


def replicate():
    base, _ = build_suite(oracle)
    _, grades = tables()
    vectors = inputs(SEED)
    cases, owners = {}, {}
    for m, original in base.cases.items():
        by_text = {}
        kernels = {"c": original.kernels["c"]}
        for stage in STAGES:
            for s in SEATS:
                text, valid = grades[s, m, stage]
                if not valid:
                    continue
                key = by_text.setdefault(text, f"nova_{stage}_{s}")
                owners[s, m, stage] = key
                kernels[key] = Kernel(module(m, text) + LOOP, key)
        samples = {
            order: (xs, [oracle.level(m, x) for x in xs], original.samples[order][2])
            for order, xs in vectors.items()
        }
        pairs = tuple(("c", k) for k in kernels)
        cases[m] = Case(kernels, samples, pairs, original.verify)
    return Study(cases, SEED, base.rounds), owners


def paired(scores, a, b):
    """Condition on the third session. Keep both tasks of each seat together."""
    diffs = [row[b] - row[a] for row in scores]
    count = sum(
        abs(sum(x * y for x, y in zip(diffs, signs, strict=True))) >= abs(sum(diffs))
        for signs in product((-1, 1), repeat=len(diffs))
    )
    return sum(diffs), count / 2 ** len(diffs)


def waves(ok):
    rows = []
    for block in sorted({v[0] for v in SEATS.values()}):
        row = {
            arm: sum((s, m) in ok for m in DATA)
            for s, (wave, _, arm) in SEATS.items()
            if wave == block
        }
        assert set(row) == set(ARMS)
        rows.append(row)
    return rows


def main_result():
    study, owners = build_suite(oracle)
    stats = metrics(study, HERE / "native", False)
    ok = accepted(owners, stats, "gcc")
    rows = waves(ok)
    for i, row in enumerate(rows):
        print(i, *(f"{a}={row[a]}" for a in ARMS))
    for a, b in combinations(ARMS, 2):
        diff, p = paired(rows, a, b)
        print(b, "minus", a, diff, "p", p, "adjusted", min(1, p * 3))
    return {tool: accepted(owners, stats, tool) for tool in TOOLCHAINS}


def builds(root):
    records = read(root / "builds.csv")
    print("tool mode builds median_ms median_bytes distinct_batch_hashes_by_task")
    for tool in TOOLCHAINS:
        groups = {}
        for r in records:
            if r["tool"] == tool:
                groups.setdefault(r["mode"].split("_")[0], []).append(r)
        for label, rows in groups.items():
            print(
                tool,
                label,
                len(rows),
                round(median(int(r["ns"]) for r in rows) / 1e6, 2),
                median(int(r["size"]) for r in rows),
                [len({r["assembly"] for r in rows if r["case"] == m}) for m in DATA],
            )


def transition(early, late, arm, which=None):
    domain = {
        (s, m)
        for s, (_, order, group) in SEATS.items()
        if arm == group
        for i, m in enumerate(order, 1)
        if which in (None, m, i)
    }
    return tuple(len(domain & hits) for hits in (early, late, late - early, early - late))


def summary(study, owners, root):
    main = main_result()
    builds(HERE / "native")
    builds(root)
    stats = metrics(study, root)
    for tool in TOOLCHAINS:
        early, late = [
            accepted({(s, m): k for (s, m, t), k in owners.items() if stage == t}, stats, tool)
            for stage in STAGES
        ]
        print(tool, "changed classification vs main", sorted(late ^ main[tool]))
        print("arm first/final/new/lost by all, A, B, position 1, position 2")
        for arm in ARMS:
            print(arm, *[transition(early, late, arm, z) for z in (None, "A", "B", 1, 2)])


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    g = p.add_mutually_exclusive_group()
    g.add_argument("--new", type=Path)
    g.add_argument("--sanitize", action="store_true")
    g.add_argument("--detail", action="store_true")
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    root = args.new or HERE / "replicate"
    study, owners = replicate()
    if args.new or args.sanitize:
        if args.new and root.exists():
            p.error("use an unused directory")
        with tempfile.TemporaryDirectory() as work:
            paths, records = study.prepare(Path(work), args.sanitize)
            if args.new:
                study.run(root, paths, records)
    if args.detail:
        study.report(root)
    elif not args.sanitize:
        summary(study, owners, root)
