"""One fixed input. Pair two Zed libraries with different output oracles."""

import argparse
import os
from pathlib import Path
from random import Random
from statistics import median
import tempfile

from compare import HERE, HOST, ROUNDS, SEED, Extended, Kernel, compile_one, digest, extended, ratios
from kernels import edge_inputs, model
from versus_c.calls.measure import read, write

NAMES = ("invoice", "identity")
ORDER = "8191-random"
XS, YS, _ = extended("invoice").samples[ORDER]
REPS = 32


def schedule():
    flips = [0, 1] * (ROUNDS // 2)
    Random(SEED).shuffle(flips)
    return flips


def run(root, tmp):
    os.sched_setaffinity(0, {0})
    builds, rows = [], []
    for name in NAMES:
        kernel = Kernel((HERE / f"{name}.zed").read_text(), "zed")
        folder = tmp / name
        record = compile_one(folder, "gcc", kernel, False, HOST)
        builds.append(dict(case=name, **record))
        for xs in ([], edge_inputs()):
            expected = xs if name == "identity" else [model(name, x) for x in xs]
            assert Extended.invoke(folder / "app", xs)[0] == expected
    for flip in schedule():
        ns = [0, 0]
        for i in (flip, 1 - flip):
            got, ns[i], _ = Extended.invoke(tmp / NAMES[i] / "app", XS, REPS)
            assert got == (YS, XS)[i]
        rows.append(dict(order=ORDER, reps=REPS, flip=flip, invoice=ns[0], identity=ns[1]))
    root.mkdir()
    write(root / "builds.csv", builds)
    write(root / "pairs.csv", rows)


def replay(root, data):
    controls = {r["binary"] for r in read(data / "builds.csv") if r["mode"] == "zed"}
    for name, row in zip(NAMES, read(root / "builds.csv"), strict=True):
        assert row["case"] == name and row["source"] == digest((HERE / f"{name}.zed").read_bytes())
        if name == "invoice":
            assert controls == {row["binary"]}
    pairs = []
    for flip, row in zip(schedule(), read(root / "pairs.csv"), strict=True):
        assert row["order"] == ORDER and int(row["reps"]) == REPS and int(row["flip"]) == flip
        pairs.append((int(row["invoice"]), int(row["identity"]), flip))
        assert min(pairs[-1][:2]) > 0
    for i, name in enumerate(NAMES):
        print(name, round(median(p[i] for p in pairs) / (len(XS) * REPS), 2), "ns/word")
    values = ratios(pairs)
    print("identity/invoice all halves BA AB", *(round(x, 4) for x in values))
    print("above half", min(values[-2:]) > 0.5)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--new", type=Path)
    parser.add_argument("--data", type=Path, default=HERE / "data")
    args = parser.parse_args()
    if not __debug__ or (args.new and args.new.exists()):
        parser.error("keep assertions and use a new directory")
    if args.new:
        with tempfile.TemporaryDirectory() as work:
            run(args.new, Path(work))
    replay(args.new or HERE / "boundary", args.data)
