"""Reproduce the event log study without overwriting existing measurements."""

import argparse
import csv
from itertools import product
import json
import os
from pathlib import Path
from random import Random
import subprocess as sp
from tempfile import TemporaryDirectory

from journal_build import (
    HERE,
    FLAGS,
    LINKS,
    LLD,
    MODES,
    build,
    digest,
    refusal,
    runtime,
)
from journal_data import samples, validate

SEED = 201519
ROUNDS = 24
DEFAULT = HERE / "journal19"


def schedule(inputs):
    rng = Random(SEED)
    keys = list(product(inputs, LINKS, MODES))
    first = {k: rng.sample(range(ROUNDS), ROUNDS // 2) for k in keys}
    for r in range(ROUNDS):
        rng.shuffle(keys)
        for key in keys:
            yield r, *key, "AB" if r in first[key] else "BA"


def invoke(root, exe, case):
    p = sp.run(
        [root / "run", exe, case["fmt"], root / case["key"]],
        capture_output=True,
        check=True,
    )
    assert not p.stderr
    count, t, v, kernel, full, peak = map(int, p.stdout.split())
    assert (count, t, v) == (case["count"], case["time_sum"], case["value_sum"])
    assert full > kernel > 0 and peak >= 0
    return dict(kernel=kernel, full=full, rss=peak)


def measure(root, paths, inputs):
    for case in inputs.values():
        for exe in paths.values():
            invoke(root, exe, case)
    for r, key, link, ref, order in schedule(inputs):
        row = dict(round=r, key=key, link=link, ref=ref, order=order)
        for side in order:
            mode = ref if side == "A" else "solo"
            result = invoke(root, paths[mode, link], inputs[key])
            row.update({side + name: value for name, value in result.items()})
        yield row


def write(folder, name, rows):
    with (folder / (name + ".csv")).open("x", newline="") as out:
        first = True
        for row in rows:
            if first:
                w = csv.DictWriter(out, fieldnames=row, lineterminator="\n")
                w.writeheader()
                first = False
            w.writerow(row)
            if name == "timing" and row["round"] % 4 == 0:
                out.flush()


def metadata(root):
    env = runtime.environment(0)
    env.update(
        flags=FLAGS,
        rust=runtime.RUST,
        seed=SEED,
        rounds=ROUNDS,
        llvm=digest(Path(os.environ["NOVA_LLVM_LIB"])),
        refusal=refusal(root),
        host=digest(HERE / "journal.c"),
        timer=digest(HERE / "journal_run.c"),
        wrapper=digest(root / "run"),
    )
    for name, tool in [("gcc", "gcc"), ("ld", "ld"), ("lld", LLD)]:
        env["versions"][name] = sp.check_output(
            [tool, "--version"], text=True
        ).splitlines()[0]
    return env


def run(args, root):
    paths, builds, costs = build(root, args.sanitize)
    validate(root, paths)
    inputs = {s["key"]: s for s in samples(root, paths)}
    assert len(inputs) == 16
    print(len(paths), "executables validated", flush=True)
    if args.sanitize:
        return
    env = metadata(root)

    def strings(rows):
        return [{k: str(v) for k, v in row.items()} for row in rows]

    if args.repeat:
        assert strings(builds) == runtime.read(DEFAULT / "builds.csv")
        assert strings(inputs.values()) == runtime.read(DEFAULT / "inputs.csv")
    if args.match:
        assert strings(builds) == runtime.read(args.folder / "builds.csv")
        assert strings(inputs.values()) == runtime.read(args.folder / "inputs.csv")
        assert env == json.loads((args.folder / "env.json").read_text())
        print("inputs, environment, builds and refusal matched")
        return
    if args.new:
        args.new.mkdir()
        (args.new / "env.json").write_text(json.dumps(env, indent=2) + "\n")
        write(args.new, "builds", builds)
        write(args.new, "costs", costs)
        write(args.new, "inputs", inputs.values())
        write(args.new, "timing", measure(root, paths, inputs))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    parser = argparse.ArgumentParser()
    parser.add_argument("--folder", type=Path)
    parser.add_argument(
        "--repeat", action="store_true", help="use the second ordering and archive"
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--new", type=Path)
    group.add_argument("--match", action="store_true")
    group.add_argument("--sanitize", action="store_true")
    args = parser.parse_args()
    if args.repeat:
        SEED += 1
    if not args.folder:
        args.folder = HERE / "journal19_repeat" if args.repeat else DEFAULT
    if args.new or args.match or args.sanitize:
        if args.new and args.new.exists():
            parser.error("output already exists")
        if args.new and os.sched_getaffinity(0) != {0}:
            parser.error("use taskset -c 0")
        with TemporaryDirectory() as tmp:
            run(args, Path(tmp))
    if not args.sanitize:
        from journal_report import report

        report(args.new or args.folder, schedule, ROUNDS)
