"""D134 driver, direct pairs to two C references. Run in a private process."""
from argparse import ArgumentParser
from contextlib import contextmanager
from itertools import product
from pathlib import Path
from random import Random
from struct import pack, unpack_from
from types import SimpleNamespace
from unittest.mock import patch

import open_time as primary
import languages as lang
from open_time import DIRS, SEEDS, grid_time, rt

native = rt.native
ROOT = primary.ROOT / "languages"
DRIVER = native.ROOT / "driver.c"
ORDERS = ("random", "grouped", "early", "none", "dense")
REPS = 32
REFS = ("c", "record")
MODES = (*primary.MODES, *lang.EXTRA)
PAIRS = tuple(product(MODES, REFS))
COMMON = ("source", "trace", "unit", "emitted", "object_hash", "object_text", "object_size")


def inputs(seed):
    samples = primary.grid.inputs(seed)
    selected = {}
    # grid_time.collect passes probes[-2] to the first untimed invocation.
    for key in product(rt.TASKS, ("early", "none", "dense", "random", "grouped")):
        raw, row = samples[key]
        assert unpack_from("<QQ", raw) == (row["n"], row["reps"]) == (native.N, 128)
        selected[key] = raw[:8] + pack("<Q", REPS) + raw[16:], dict(row, reps=REPS)
    assert selected.keys() == set(product(rt.TASKS, ORDERS))
    return selected


def sources():
    extra = {(t, m): native.foreign.source(t, m) for t, m in product(rt.TASKS, lang.EXTRA)}
    return {**primary.sources(), **extra}


def expected(apps):
    assert apps == sources()
    common = {k: v for k, v in apps.items() if k[1] in primary.MODES}
    external = {k: lang.external(*k, v) for k, v in apps.items() if k[1] in lang.EXTRA}
    return {**primary.expected(common), **external}


def build(folder, cc, task, mode, source, probes, *, san, timed):
    builder = lang.build if mode in lang.EXTRA else primary.control.build
    row = builder(folder, cc, task, mode, source, probes, san=san, timed=timed)
    if san and mode in lang.EXTRA:
        assert mode in ("cpp", "goose")
        primary.control.instrumented(folder/"driver.o", "main")
        primary.control.instrumented(folder/"work.o", "solve" if mode == "cpp" else "accumulate")
    return row


def shuffle_seed(seed):
    return f"digitopen/languages/{seed}"


def metadata(seed):
    return dict(lang.metadata(seed), orders=list(ORDERS), shuffle=shuffle_seed(seed))


@contextmanager
def experiment(*, san=False):
    modes = tuple(m for m in MODES if not san or m in primary.MODES
                  or m in native.foreign.SANITIZABLE)
    grid = SimpleNamespace(ORDERS=ORDERS, inputs=inputs)
    with primary.experiment(), patch.multiple(
        grid_time, grid=grid, MODES=modes, sources=sources, expected=expected, metadata=metadata,
    ), patch.multiple(native, DRIVER=DRIVER, inputs=inputs, ORDERS=ORDERS, REPS=REPS), patch.multiple(
        rt, CC=("gcc",), TOOLS=lang.TOOLS, MODES=modes, PAIRS=PAIRS, sources=sources,
        expected_builds=expected, build=build, environment=lang.environment, metadata=metadata,
        Random=lambda seed: Random(shuffle_seed(seed)),
    ):
        yield


def verify_runs(runs, originals):
    assert len(runs) == len(originals) == 2
    for series in (runs, originals):
        assert series[0][0] == series[1][0], "machine mismatch"
        left, right = (run[1] for run in series)
        assert left.keys() == right.keys()
        for key in left:
            for field in primary.FIELDS:
                assert left[key][field] == right[key][field], (key, field)
    for (host, builds, _), (base, old, _) in zip(runs, originals, strict=True):
        assert host == dict(base, versions=host["versions"]), "machine mismatch"
        assert base["versions"].items() <= host["versions"].items(), "tool mismatch"
        for key in product(("gcc",), rt.TASKS, primary.MODES):
            for field in COMMON:
                assert builds[key][field] == old[key][field], (key, field)


def verify_inputs(rows, originals):
    by_key = {(r["task"], r["order"]): r for r in originals}
    keys = set(product(rt.TASKS, ORDERS))
    assert len(rows) == len(keys) and {(r["task"], r["order"]) for r in rows} == keys
    for row in rows:
        key = row["task"], row["order"]
        assert by_key[key]["reps"] == "128"
        assert row == dict(by_key[key], reps=str(REPS)), key


def load(root, runtime):
    def replay(path):
        return [rt.replay(path/name, seed) for name, seed in zip(DIRS, SEEDS, strict=True)]

    with experiment():
        runs = replay(root)
    with primary.experiment():
        originals = replay(runtime)
    verify_runs(runs, originals)
    for name in DIRS:
        verify_inputs(native.read(root/name/"inputs.csv"), native.read(runtime/name/"inputs.csv"))
    return runs, originals


def gates(task, order, stats):
    assert len(stats) == 2
    worst, peaks = {}, dict.fromkeys(MODES, 0)
    noise = 0
    for app, ref in PAIRS:
        cell = [s["gcc", task, order, app, ref] for s in stats]
        worst[app, ref] = max(r[0] for r in cell)
        for ratio, p, q in cell:
            peaks[app] = max(peaks[app], p)
            peaks[ref] = max(peaks[ref], q)
            noise += app == ref and not .95 <= ratio <= 1.05
    passed = {m: peaks[m] <= 32768 and all(worst[m, ref] <= 1.10 for ref in REFS) for m in MODES}
    return worst, peaks, noise, passed


def gaps(order, stats):
    # No defer/window pair in this schedule. Keep the two controls and seeds separate.
    def ratio(mode, ref):
        return stats["gcc", "S", order, mode, ref][0]

    return tuple(ratio("defer", ref)/ratio("window", ref) for ref in REFS)


def report(root, runtime):
    runs, originals = load(root, runtime)
    for name, seed, (_, builds, stats), (_, _, old) in zip(DIRS, SEEDS, runs, originals, strict=True):
        for key, row in builds.items():
            print("build", seed, *key, row["object_text"], row["size"])
        with patch.object(primary.grid, "REPS", dict.fromkeys(ORDERS, REPS)):
            primary.details(root/name, seed, stats)
        for order in ("early", "none"):
            direct = old["gcc", "S", order, "defer", "window"][0]
            indirect = gaps(order, stats)
            print("S", seed, order, "primary direct", f"{direct:.6f}", "indirect via c record",
                  *(f"{v:.6f}" for v in indirect), "indirect_le_0.75", max(indirect) <= .75)
    for task, order in product(rt.TASKS, ORDERS):
        worst, peaks, noise, passed = gates(task, order, [s for _, _, s in runs])
        for mode in MODES:
            print("worst", task, order, mode, *(f"{worst[mode, ref]:.6f}" for ref in REFS),
                  "peak", peaks[mode], "both_C_ok", passed[mode])
        print("self_noise", task, order, noise)


def main():
    parser = ArgumentParser()
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--runtime", type=Path, default=primary.ROOT)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--verify", action="store_true")
    action.add_argument("--sanitize", action="store_true")
    action.add_argument("--new", type=Path)
    parser.add_argument("--second", action="store_true")
    args = parser.parse_args()
    if not __debug__ or (args.second and not args.new) or (args.new and args.new.exists()):
        parser.error("keep assertions, use --second with --new, choose a fresh path")
    if args.new:
        seed = SEEDS[args.second]
        args.new.parent.mkdir(parents=True, exist_ok=True)
        with experiment():
            grid_time.collect(seed, args.new)
            rt.replay(args.new, seed)
    elif args.verify or args.sanitize:
        with experiment(san=args.sanitize):
            for seed in SEEDS:
                grid_time.collect(seed, san=args.sanitize)
    else:
        report(args.root, args.runtime)


if __name__ == "__main__":
    main()
