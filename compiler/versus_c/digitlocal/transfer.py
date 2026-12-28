"""Reprice the same D134 submissions at 65537 rows against both layouts of manual C."""
from argparse import ArgumentParser
from contextlib import contextmanager, nullcontext
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import miss_time as miss
import replay
from replay import native, rt

ROOT = replay.ROOT / "transfer"
SEEDS = (201799, 201800)
REFS = miss.REFS
LOCALS = tuple(f"local{i}" for i in replay.IDS)
MODES = (*REFS, *LOCALS)
PAIRS = (("c", "c"), ("record", "record"), ("record", "c"), *product(LOCALS, REFS))
FIELDS = ("source", "trace", "unit", "object_hash", "object_size", "object_text",
          "binary", "size", "text")


def sources():
    archived = replay.sources()
    return {(t, m): miss.record_ref.source(t) if m == "record" else archived[t, m]
            for t, m in product(rt.TASKS, MODES)}


def generate(src, mode):
    return miss.generate(src, mode) if mode == "record" else replay.generate(src, mode)


def identity(task, mode, src, code, trace):
    identify = miss.identity if mode == "record" else replay.identity
    return identify(task, mode, src, code, trace)


def expected(apps):
    assert apps == sources()
    # Check every archived decision and the entire local/window edit before building.
    original = replay.expected(replay.sources())
    return {key: miss.identity(*key, src, src, None) if key[1] == "record" else original[key]
            for key, src in apps.items()}


def build(folder, cc, task, mode, *args, **kwargs):
    # The generic builder adds Nova's bridge to every mode other than "c".
    bridge = patch.object(native, "bridge", lambda t: "") if mode == "record" else nullcontext()
    with bridge:
        return miss.build(folder, cc, task, mode, *args, **kwargs)


@contextmanager
def experiment():
    with replay.experiment(), patch.object(native, "N", 65537), patch.multiple(
        rt, MODES=MODES, PAIRS=PAIRS, SEEDS=SEEDS, sources=sources,
        generate=generate, identity=identity, expected_builds=expected, build=build,
    ):
        yield


def match(current, reference, modes):
    """Compare every selected artifact, including both compilers and both tasks."""
    for key in product(rt.CC, rt.TASKS, modes):
        for field in FIELDS:
            assert current[key][field] == reference[key][field], (key, field)


def series(root, verbose=False):
    first, repeat = [rt.replay(root / name, seed, verbose=verbose)
                     for name, seed in zip(("first", "repeat"), rt.SEEDS, strict=True)]
    assert first[0] == repeat[0], root
    match(first[1], repeat[1], rt.MODES)
    return first[0], first[1], (first[2], repeat[2])


def audit(current, archived, controls):
    assert current[0] == archived[0] == controls[0]
    match(current[1], archived[1], ("c", *LOCALS))
    match(current[1], controls[1], REFS)
    print("same machine and builds", len(current[1]), "local and c from replay, c and record from miss")


def profile(runs, cc):
    assert len(runs) == 2

    def cells(task, app, ref):
        return [r[cc, task, order, app, ref] for r in runs for order in native.ORDERS]

    runtime = {}
    for task in rt.TASKS:
        peaks = {mode: max(r[cc, task, order, a, b][role]
                           for r in runs for order in native.ORDERS for a, b in PAIRS
                           for role, name in enumerate((a, b), 1) if name == mode)
                 for mode in MODES}
        for ref in REFS:
            for (seed, order), (ratio, pa, pr) in zip(
                product(SEEDS, native.ORDERS), cells(task, ref, ref), strict=True
            ):
                print("control", cc, task, ref, seed, order, f"{ratio:.6f}", pa, pr,
                      "noise" if not .95 <= ratio <= 1.05 else "ok")
        print("record/c", cc, task, *(f"{v[0]:.6f}" for v in cells(task, "record", "c")),
              "KiB c record", *(peaks[m] for m in REFS))
        for i, app in enumerate(LOCALS):
            for ref in REFS:
                rates = [x[0] for x in cells(task, app, ref)]
                runtime[ref, task, i] = max(rates), peaks[app]
                print("direct", cc, task, i, "local/" + ref, *(f"{r:.6f}" for r in rates),
                      "worst", f"{max(rates):.6f}")
            worst = max(runtime[ref, task, i][0] for ref in REFS)
            runtime["both", task, i] = worst, peaks[app]
            print("program", cc, task, i, "both", f"{worst:.6f}", "KiB", peaks[app],
                  "pass_110", worst <= 1.10 and peaks[app] <= 32768)
    return runtime


def report(rows, runs):
    passed = True
    for cc in rt.CC:
        runtime = profile(runs, cc)
        # Reuse the same prices and sensitivity limits. Here mode names the reference.
        with patch.object(replay, "MODES", (*REFS, "both")):
            wins = replay.prices(rows, cc, runtime)
        passed &= wins["both", 1.10] == 12
    print("all pass against both C layouts on both profiles", passed)
    return passed


def main():
    parser = ArgumentParser()
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--replay", type=Path, default=replay.ROOT / "replay")
    parser.add_argument("--miss", type=Path, default=miss.ROOT)
    parser.add_argument("--verbose", action="store_true")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--new", type=Path)
    action.add_argument("--verify", action="store_true")
    action.add_argument("--sanitize", action="store_true")
    parser.add_argument("--second", action="store_true")
    args = parser.parse_args()
    if not __debug__ or (args.second and not args.new) or (args.new and args.new.exists()):
        parser.error("keep assertions, use --second with --new, choose a fresh path")
    rows = replay.ledger()
    with replay.experiment():
        archived = series(args.replay)
    with experiment():
        if args.new:
            seed = SEEDS[args.second]
            rt.collect(args.new, seed)
            rt.replay(args.new, seed, verbose=args.verbose)
            return
        if args.verify or args.sanitize:
            with TemporaryDirectory() as work:
                replay.verify(Path(work), args.sanitize)
            for seed in SEEDS:
                rt.collect(None, seed, san=args.sanitize)
            return
        current = series(args.root, args.verbose)
    with miss.experiment():
        controls = series(args.miss)
    audit(current, archived, controls)
    report(rows, current[2])


if __name__ == "__main__":
    main()
