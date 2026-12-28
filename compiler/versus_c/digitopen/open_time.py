"""Measure D130 on 17 shapes. Isolate the open-prefix implementation in one process."""
from argparse import ArgumentParser
from collections import defaultdict
from contextlib import contextmanager
from itertools import product
from pathlib import Path
from statistics import median, quantiles
from unittest.mock import patch

import open_scan
import open_inputs as grid
import open_delta
import grid_time
import miss_time as control
from local_time import PROGRAMS, wide, rt, ir01

ROOT = Path(__file__).resolve().parent
SEEDS = grid.SEEDS
SUBJECT = "defer"
MODES = (*control.REFS, *open_scan.MODES)
PAIRS = (
    (SUBJECT, "window"), (SUBJECT, "local"), (SUBJECT, "c"), (SUBJECT, "record"),
    ("local", "window"), ("record", "c"), *((m, m) for m in MODES),
)
DIRS = ("first", "repeat")
FIELDS = ("source", "trace", "unit", "binary", "object_hash", "text",
          "object_text", "size", "object_size")


def sources():
    base = control.sources()
    return {(t,m): PROGRAMS[t] if m == SUBJECT else base[t,m]
            for t, m in product(rt.TASKS, MODES)}


def generate(src, mode):
    if mode != SUBJECT:
        return control.generate(src, mode)
    task, = [t for t, text in PROGRAMS.items() if src == text]
    with open_scan.compiler(mode):
        comp, _ = ir01.optimize(src, compact=True, library=True, digits=True)
        return comp.build(library=True) + wide.BRIDGE(task), comp.trace["work"]["digits"]


def identity(task, mode, src, code, trace):
    old = "local" if mode == SUBJECT else mode
    return dict(control.identity(task, old, src, code, trace), mode=mode)


def expected(apps):
    assert apps == sources()
    units = {k: generate(text, k[1]) for k, text in apps.items()}
    for t in rt.TASKS:
        window, trace = units[t, "window"]
        for m in ("local", SUBJECT):
            code, decision = units[t,m]
            assert trace == decision
            open_delta.check_scan(window, code, mode=m)
        assert len({units[t,m][0] for m in MODES}) == len(MODES)
    return {k: identity(*k, text, *units[k]) for k, text in apps.items()}


@contextmanager
def experiment():
    # The variable-length collector omits LTO. generate() returns complete units.
    with patch.multiple(grid_time, grid=grid, MODES=MODES, sources=sources,
                        expected=expected), patch.multiple(
        rt.native, bridge=lambda task: "", DRIVER=grid_time.DRIVER, inputs=grid.inputs,
        ORDERS=grid.ORDERS), patch.multiple(
        rt, MODES=MODES, SEEDS=SEEDS, PAIRS=PAIRS, sources=sources, generate=generate,
        identity=identity, expected_builds=expected, metadata=grid_time.metadata, build=control.build,
    ):
        yield


def verify_runs(runs, previous):
    assert len(runs) == len(previous) == 2
    for series in (runs, previous):
        assert series[0][0] == series[1][0], "machine mismatch"
        for key, a in series[0][1].items():
            b = series[1][1][key]
            assert all(a[k] == b[k] for k in FIELDS), key
    assert runs[0][0] == previous[0][0], "machine mismatch"
    for key, a in runs[0][1].items():
        if key[-1] != SUBJECT:
            b = previous[0][1][key]
            assert all(a[k] == b[k] for k in FIELDS), key


def details(dest, seed, stats):
    groups = defaultdict(list)
    for row in rt.native.read(dest/"timing.csv"):
        key = tuple(row[k] for k in ("cc", "task", "order", "app", "ref"))
        app, ref = int(row["ns_app"]), int(row["ns_ref"])
        n = grid.REPS[key[2]]
        groups[key].append((app/ref, int(row["flip"]), app/n, ref/n))
    for key, samples in sorted(groups.items()):
        rates, flips, apps, refs = zip(*samples)
        q1, mid, q3 = quantiles(rates, method="inclusive")
        assert mid == stats[key][0] and len(rates) == 32 and sum(flips) == 16
        sides = [median(r for r, f, *_ in samples if f == s) for s in (0,1)]
        noisy = key[-2] == key[-1] and not .95 <= mid <= 1.05
        print("cell", seed, *key, "ns", f"{median(apps):.3f}", f"{median(refs):.3f}",
              "q", *(f"{v:.6f}" for v in (q1,mid,q3)), "AB BA", *(f"{v:.6f}" for v in sides),
              "wins", sum(r < 1 for r in rates), "KiB", *stats[key][1:],
              *(["noise"] if noisy else []))


def gates(cc, task, order, stats):
    assert len(stats) == 2
    worst = {}
    peak = noise = 0
    for app, ref in PAIRS:
        cell = [s[cc,task,order,app,ref] for s in stats]
        for ratio, p, q in cell:
            if app == SUBJECT:
                peak = max(peak, p)
            if ref == SUBJECT:
                peak = max(peak, q)
            noise += app == ref and not .95 <= ratio <= 1.05
        if app != ref:
            worst[app, ref] = max(r[0] for r in cell)
    fast = (cc, task) == ("gcc", "S") and order in ("early", "none")
    window = worst[SUBJECT, "window"] <= (.75 if fast else 1.05)
    baseline = order not in grid.LARGE or (
        peak <= 32768 and all(worst[SUBJECT, name] <= 1.10 for name in control.REFS))
    return worst, peak, noise, window, baseline


def load(root, reference):
    with experiment():
        runs = [rt.replay(root/name, seed) for name, seed in zip(DIRS, SEEDS, strict=True)]
    with control.experiment():
        previous = [rt.replay(reference/name, seed)
                    for name, seed in zip(DIRS, control.SEEDS, strict=True)]
    verify_runs(runs, previous)
    return runs


def report(root, reference):
    runs = load(root, reference)
    for name, seed, (_, builds, stats) in zip(DIRS, SEEDS, runs, strict=True):
        for key, row in builds.items():
            print("build", seed, *key, row["object_text"], row["size"])
        details(root/name, seed, stats)
    passed = True
    for cc, task, order in product(rt.CC, rt.TASKS, grid.ORDERS):
        worst, peak, noise, w, c = gates(cc, task, order, [s for _, _, s in runs])
        print("worst", cc, task, order, *(f"{a}/{b} {r:.6f}" for (a,b),r in worst.items()),
              "peak", peak, "noise", noise, "window_ok", w, "long_C_ok", c)
        passed &= w and c
    print("all runtime gates", passed)


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--reference", type=Path, default=control.ROOT)
    action = p.add_mutually_exclusive_group()
    action.add_argument("--verify", action="store_true")
    action.add_argument("--sanitize", action="store_true")
    action.add_argument("--new", type=Path)
    p.add_argument("--second", action="store_true")
    args = p.parse_args()
    if not __debug__ or (args.second and not args.new) or (args.new and args.new.exists()):
        p.error("keep assertions, use --second with --new, choose a fresh path")
    if args.new:
        seed = SEEDS[args.second]
        with experiment():
            grid_time.collect(seed, args.new)
            rt.replay(args.new, seed)
    elif args.verify or args.sanitize:
        with experiment():
            for seed in SEEDS:
                grid_time.collect(seed, san=args.sanitize)
    else:
        report(args.root, args.reference)
