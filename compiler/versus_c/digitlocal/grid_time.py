"""Measure D130 on short and sparse inputs with the original objects and more calls."""
from argparse import ArgumentParser
from collections import defaultdict
from contextlib import contextmanager
from itertools import product
import os
from pathlib import Path
from statistics import median, quantiles
from tempfile import TemporaryDirectory
from unittest.mock import patch

import grid_inputs as grid
from grid_inputs import trial, native, digest
from local_time import rt

ROOT = trial.ROOT / "grid"
DRIVER = Path(__file__).with_name("grid.c")
MODES = ("c", *trial.scan.MODES)
PAIRS = (("local", "window"), ("branch", "window"), ("local", "c"),
         ("window", "window"), ("local", "local"), ("c", "c"), ("local", "mask"))


def sources():
    return {k: v for k, v in trial.sources().items() if k[1] in MODES}


def expected(apps):
    source_ids = trial.expected(trial.sources())
    assert apps == sources()
    return {k: source_ids[k] for k in apps}


def metadata(seed):
    return dict(trial.wide.metadata(seed), reps=grid.REPS,
                n={label: grid.N if label in grid.LARGE else int(label) for label in grid.ORDERS})


@contextmanager
def experiment():
    with trial.experiment(), patch.multiple(native, ORDERS=grid.ORDERS, inputs=grid.inputs,
                                           DRIVER=DRIVER), patch.multiple(
        rt, MODES=MODES, PAIRS=PAIRS, sources=sources, expected_builds=expected, metadata=metadata,
    ):
        yield


def collect(seed, target=None, san=False):
    timed = target is not None
    assert not (san and timed)
    if timed:
        target.mkdir()
        os.sched_setaffinity(0, {0})
        assert os.sched_getaffinity(0) == {0}
        machine = rt.environment()
    if san:
        os.environ["ASAN_OPTIONS"] = "detect_leaks=0"
    samples = grid.inputs(seed)
    probes = {t: [] for t in rt.TASKS}
    for (task, label), (raw, _) in samples.items():
        probes[task].append(raw[:8] + bytes(8) + raw[16:])
    applications = sources()
    manifest = expected(applications)
    with TemporaryDirectory() as work:
        tmp = Path(work)
        rows = []
        for cc, task, mode in product(rt.CC, rt.TASKS, MODES):
            key = task, mode
            row = rt.build(tmp/f"{cc}_{task}_{mode}", cc, task, mode, applications[key],
                           probes[task], san=san, timed=timed)
            assert all(row[k] == v for k, v in manifest[key].items())
            rows.append(row)
        print(seed, len(rows), "builds", len(rows)*len(grid.ORDERS), "checked packets", flush=True)
        if timed:
            native.write(target/"inputs.csv", [r for _, r in samples.values()])
            native.write(target/"builds.csv", rows)
            native.write(target/"timing.csv", rt.measure(tmp, samples, seed))
            hashes = {s: digest((target/f"{s}.csv").read_bytes()) for s in rt.TABLES}
            rt.save(target/"env.json", dict(**metadata(seed), machine=machine, hashes=hashes))


def compare(folder, original, seed):
    with trial.experiment():
        previous, binaries, _ = rt.replay(original, seed)
    with experiment():
        machine, builds, stats = rt.replay(folder, seed)
    assert previous == machine
    for key, row in builds.items():
        for field in ("source", "unit", "object_hash", "object_text", "trace"):
            assert binaries[key][field] == row[field], (key, field)
    rows = native.read(folder/"inputs.csv")
    repeated = {(r["task"], r["order"]): r for r in rows}
    for r in native.read(original/"inputs.csv"):
        saved = repeated[r["task"], r["order"]]
        assert all(saved[k] == v for k, v in r.items())
    print("seed", seed, "same objects", len(builds))
    for r in rows:
        print("input", *(r[k] for k in ("task", "order", "n", "reps", "count", "stop", "path")))
    grouped = defaultdict(list)
    for row in native.read(folder/"timing.csv"):
        key = tuple(row[k] for k in ("cc", "task", "order", "app", "ref"))
        app, ref = int(row["ns_app"]), int(row["ns_ref"])
        calls = grid.REPS[row["order"]]
        grouped[key].append((app/ref, int(row["flip"]), app/calls, ref/calls))
    for key, samples in sorted(grouped.items()):
        rates, flips, apps, refs = zip(*samples)
        q1, mid, q3 = quantiles(rates, method="inclusive")
        assert mid == stats[key][0] and len(rates) == 32 and sum(flips) == 16
        sides = (median(r for r, f, *_ in samples if f == s) for s in (0, 1))
        print("cell", seed, *key, "ns", f"{median(apps):.3f}", f"{median(refs):.3f}",
              "q", *(f"{v:.5f}" for v in (q1, mid, q3)), "AB BA", *(f"{x:.5f}" for x in sides),
              "KiB", *stats[key][1:],
              *(["noise"] if key[-2] == key[-1] and not .95 <= mid <= 1.05 else []))
    return machine, builds, stats


def report(runs):
    (first, original, _), (second, repeated, _) = runs
    assert first == second, "machine mismatch"
    for key, row in original.items():
        other = repeated[key]
        for field in ("unit", "binary", "object_hash", "text", "object_text", "size"):
            assert row[field] == other[field]
    for cc, task, label in product(rt.CC, rt.TASKS, grid.ORDERS):
        worst = {}
        peak = 0
        noise = 0
        for app, ref in PAIRS:
            key = cc, task, label, app, ref
            pair = [s[key] for _, _, s in runs]
            for r, pa, pr in pair:
                if app == ref:
                    noise += not .95 <= r <= 1.05
                if app == "local":
                    peak = max(peak, pa)
                if ref == "local":
                    peak = max(peak, pr)
            if app != ref:
                worst[app, ref] = max(v[0] for v in pair)
        print("worst", cc, task, label, *(f"{a}/{b} {r:.5f}" for (a,b),r in worst.items()),
              "peak", peak, "noise", noise, "within_105",
              worst["local", "window"] <= 1.05, worst["branch", "window"] <= 1.05)


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--runtime", type=Path, default=trial.ROOT)
    action = p.add_mutually_exclusive_group()
    action.add_argument("--new", type=Path)
    action.add_argument("--verify", action="store_true")
    action.add_argument("--sanitize", action="store_true")
    p.add_argument("--second", action="store_true")
    args = p.parse_args()
    if not __debug__ or (args.second and not args.new) or (args.new and args.new.exists()):
        p.error("keep assertions, use --second with --new, choose a fresh path")
    dirs = ("first", "repeat")
    if args.new:
        seed = trial.SEEDS[args.second]
        with experiment():
            collect(seed, args.new)
        compare(args.new, args.runtime / dirs[args.second], seed)
    elif args.verify or args.sanitize:
        with experiment():
            for seed in trial.SEEDS:
                collect(seed, san=args.sanitize)
    else:
        report([compare(args.root / name, args.runtime / name, seed)
                for name, seed in zip(dirs, trial.SEEDS, strict=True)])
