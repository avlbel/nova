"""One resident reader versus fresh Python processes with warmed filesystem caches."""
import argparse
import csv
from hashlib import sha256
from itertools import permutations
import os
from pathlib import Path
from platform import python_version
from random import Random
from statistics import median
import subprocess as sp
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from corpus import requests
from price import HERE, MODES
from reader import encode, plain, read, tokens


SEED = 201815
SCRIPT = HERE/"reader.py"


def cases():
    sources = list(requests())
    for name in ("E", "R", "directory", "versions"):
        groups = [files for label, _, _, files in sources if label == name and len(files) > 1]
        yield name, groups[0]
        if name in ("directory", "versions"):
            yield name+"-large", max(groups, key=lambda group: sum(len(b) for _, b in group))


def schedule(seed):
    orders = list(permutations(MODES))*2
    Random(seed).shuffle(orders)
    for i, block in enumerate(orders):
        for j, mode in enumerate(block):
            yield i, j, mode


def resident(paths, mode):
    files = read(paths)
    if mode == "plain":
        return plain(files)
    return encode(files, tokens if mode == "tokens" else None)


def fresh(paths, mode):
    cmd = [sys.executable, "-B", SCRIPT, "--"+mode, "--", *paths]
    child = sp.run(cmd, check=True, capture_output=True)
    assert not child.stderr
    return child.stdout


def replies(files):
    return dict(plain=plain(files), bytes=encode(files), tokens=encode(files, tokens))


def measure(files, seed):
    paths = [name for name, _ in files]
    expected = replies(files)
    with TemporaryDirectory() as folder:
        old = Path.cwd()
        try:
            os.chdir(folder)
            for name, data in files:
                path = Path(name)
                assert not path.is_absolute() and ".." not in path.parts
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("xb") as f:
                    f.write(data)
            for run in (resident, fresh):
                for mode in MODES:
                    assert run(paths, mode) == expected[mode]
                for i, j, mode in schedule(seed):
                    start = perf_counter_ns()
                    wire = run(paths, mode)
                    ns = perf_counter_ns()-start
                    assert wire == expected[mode]
                    yield [run.__name__, i, j, mode, sha256(wire).hexdigest(), ns]
        finally:
            os.chdir(old)


def collect(target):
    os.sched_setaffinity(0, {0})
    rows = []
    for index, (case, files) in enumerate(cases()):
        rows.extend([case, *row] for row in measure(files, SEED+index))
    with target.open("x", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(["case", "runner", "round", "position", "mode", "reply", "ns"])
        writer.writerows(rows)
    print("python", python_version(), "seed", SEED, "rows", len(rows))


def review(source):
    with source.open(newline="") as f:
        rows = list(csv.DictReader(f))
    log = iter(rows)
    for index, (case, files) in enumerate(cases()):
        hashes = {k:sha256(v).hexdigest() for k,v in replies(files).items()}
        for run in ("resident", "fresh"):
            times = {key:[] for key in MODES}
            for i, j, mode in schedule(SEED+index):
                row = next(log)
                assert (row["case"], row["runner"], int(row["round"]), int(row["position"]),
                        row["mode"], row["reply"]) == (case, run, i, j, mode, hashes[mode])
                ns = int(row["ns"])
                assert ns > 0
                times[mode].append(ns/1e6)
            print(case, sum(len(b) for _, b in files), run, "median ms",
                  {mode:round(median(ts), 3) for mode, ts in times.items()})
    assert next(log, None) is None


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--new", type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    if args.new:
        collect(args.new)
    review(args.new or HERE/"latency.csv")
