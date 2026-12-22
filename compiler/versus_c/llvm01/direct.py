"""Measure the unchanged-file and visible-compaction contracts side by side."""

import argparse
from itertools import product
import json
import os
from pathlib import Path
from random import Random
from struct import pack
from tempfile import TemporaryDirectory

from direct_build import HERE, LINKS, IMMUTABLE, MODES, build, driver, runtime
import journal
import journal_data as data

ROUNDS = 32
SEEDS = (2015201, 2015202)
PAIRS = (
    ("solo", "c"),
    ("orig", "c"),
    ("orig", "solo"),
    ("llvm", "solo"),
    ("call", "two"),
    ("two", "keep"),
    ("keep", "c"),
    ("call", "c"),
    ("c", "mask"),
    ("c", "cpp"),
    ("c", "rust"),
    ("c", "goose"),
    ("c", "pair"),
    ("pair", "nova"),
    ("c", "nova"),
    ("c", "c"),
    ("solo", "solo"),
    ("nova", "nova"),
)


def extremes(root, paths, immutable=IMMUTABLE):
    f = root / "extreme"
    for sign in (-1, 1):
        # Every timestamp decreases. Each subtotal exceeds signed i32.
        start = 2**31 - 1 if sign == 1 else -(2**31) + data.LIMIT
        y = 2**31 - 1 if sign == 1 else -(2**31)
        raw = b"".join(pack("<ii", start - i, y) for i in range(data.LIMIT))
        sums, state = data.model(raw)
        assert sums[0] == data.LIMIT - 1 and all(abs(v) > 2**31 for v in sums[1:])
        for fmt in data.FORMATS:
            f.write_bytes(data.encode(raw, fmt))
            data.check(paths, f, fmt, (sums, state), immutable=immutable, raw=raw)


def schedule(inputs, seed, rounds=ROUNDS, pairs=PAIRS, *, links=LINKS):
    rng = Random(seed)
    keys = list(product(inputs, links, pairs))
    first = {k: rng.sample(range(rounds), rounds // 2) for k in keys}
    for r in range(rounds):
        rng.shuffle(keys)
        for key in keys:
            yield r, *key, "AB" if r in first[key] else "BA"


def measure(root, paths, inputs, seed, orderings=schedule):
    for case in inputs.values():
        for exe in paths.values():
            journal.invoke(root, exe, case)
    for r, key, link, (a, b), order in orderings(inputs, seed):
        row = dict(round=r, key=key, link=link, a=a, b=b, order=order)
        for side in order:
            mode = a if side == "A" else b
            result = journal.invoke(root, paths[mode, link], inputs[key])
            row.update({side + name: value for name, value in result.items()})
        yield row


def run(
    args,
    root,
    folder,
    seed,
    *,
    builder=build,
    modes=MODES,
    immutable=IMMUTABLE,
    rounds=ROUNDS,
    orderings=schedule,
    archive="direct19",
    sample_source=None,
    check_inputs=None,
    reference=data.model,
    extra_cases=extremes,
    driver_source=driver,
):
    paths, builds, costs = builder(root, args.sanitize)
    data.validate(root, paths, immutable=immutable, reference=reference)
    extra_cases(root, paths, immutable)
    sample = sample_source or data.samples
    inputs = {s["key"]: s for s in sample(root, paths, immutable=immutable)}
    if check_inputs:
        check_inputs(root, paths, inputs, args.sanitize)

    def strings(rows):
        return [{k: str(v) for k, v in row.items()} for row in rows]

    if sample_source is None:
        assert strings(inputs.values()) == runtime.read(HERE / "journal19/inputs.csv")
    print(len(paths), "executables validated", flush=True)
    if args.sanitize:
        return
    assert len(paths) == len(modes) * len(LINKS)
    env = journal.metadata(root)
    env.update(
        seed=seed, rounds=rounds, driver=runtime.digest(driver_source().encode())
    )
    if args.match:
        assert strings(builds) == runtime.read(folder / "builds.csv")
        assert strings(inputs.values()) == runtime.read(folder / "inputs.csv")
        assert env == json.loads((folder / "env.json").read_text())
        print("inputs, environment, builds and refusal matched")
    if args.new:
        if args.repeat:
            assert strings(builds) == runtime.read(HERE / archive / "builds.csv")
        folder.mkdir()
        (folder / "env.json").write_text(json.dumps(env, indent=2) + "\n")
        journal.write(folder, "builds", builds)
        journal.write(folder, "costs", costs)
        journal.write(folder, "inputs", inputs.values())
        journal.write(folder, "timing", measure(root, paths, inputs, seed, orderings))


def main(
    run, report, seeds=SEEDS, orderings=schedule, rounds=ROUNDS, archive="direct19"
):
    if not __debug__:
        raise SystemExit("use Python without -O")
    parser = argparse.ArgumentParser()
    parser.add_argument("--folder", type=Path)
    parser.add_argument("--repeat", action="store_true")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--new", type=Path)
    group.add_argument("--match", action="store_true")
    group.add_argument("--sanitize", action="store_true")
    args = parser.parse_args()
    if args.repeat and len(seeds) < 2:
        parser.error("no repeat is defined")
    seed = seeds[args.repeat]
    folder = (
        args.new
        or args.folder
        or HERE / (archive + "_repeat" if args.repeat else archive)
    )
    if args.new or args.match or args.sanitize:
        if args.new and (folder.exists() or os.sched_getaffinity(0) != {0}):
            parser.error("use taskset -c 0 and a new folder")
        with TemporaryDirectory() as tmp:
            run(args, Path(tmp), folder, seed)
    if not args.sanitize:
        report(folder, orderings, seed, rounds)


if __name__ == "__main__":
    from direct_report import report

    main(run, report)
