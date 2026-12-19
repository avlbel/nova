"""Reorder sparse queries, never the lookup table, in the same linked program."""

import argparse
import json
import os
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from versus_c.bits.build import HERE, build, invoke
from versus_c.bits.cost import fixture, ROUNDS
from versus_c.bits.data import inputs, plan
from versus_c.bits.factkernels import lower, source
from versus_c.bits.layout import symbol
from versus_c.bits.measure import metadata, validate, print_summary
from versus_c.bits.order import CASES
from versus_c.calls.measure import read, write

SEED = 191225
MODES = ("cc-c", "cc-auto", "cc-portable", "cc-swar", "clang-portable")


def fixtures(folder=None):
    rows = []
    for label in CASES:
        ((_, xs, ks),) = [r for r in inputs(int(label)) if r[0] == "sparse"]
        assert xs.count(0) == len(xs) // 2
        grouped = [0] * xs.count(0) + [x for x in xs if x]
        for kind, a in (("shuffle", xs), ("group", grouped)):
            rows.extend(r for r in fixture(label + kind, a, ks, folder) if r["op"] == "bucket")
        assert rows[-1]["k"] == rows[-2]["k"]
    return rows


def schedule():
    cells = [("bucket", m, k) for m in MODES for k in ("shuffle", "group")]
    return plan(cells, ROUNDS, SEED, shapes=CASES)


def reference(key):
    cc, algorithm = key.split("-")
    mode = "c" if algorithm == "c" else "facts"
    suffix = "" if algorithm in ("auto", "c") else "-" + algorithm
    root = HERE / ("facts-" + cc + suffix)
    (entry,) = [
        r
        for r in read(root / "symbols.csv")
        if r["task"] == "bucket" and r["mode"] == mode and r["symbol"] == "map_popcount"
    ]
    return cc, algorithm, mode, entry


def bench(root, tmp):
    if root.exists():
        raise FileExistsError(root)
    cpu = min(os.sched_getaffinity(0))
    os.sched_setaffinity(0, {cpu})
    env = metadata(cpu, ROUNDS, SEED, tools=False)
    env.update(reps=CASES)
    builds = []
    data = fixtures(tmp)
    for key in MODES:
        cc, algorithm, mode, entry = reference(key)
        info = build(
            tmp / key,
            "c" if mode == "c" else "auto",
            cc=cc,
            single=True,
            text=source("bucket", mode),
            lower=lambda _, s: lower(mode, s, algorithm),
        )
        app = tmp / key / "app"
        code = symbol(app, "map_popcount")
        assert all(str(v) == entry[k] for k, v in code.items())
        info.update(key=key, body=code["body"])
        builds.append(info)
        for r in data:
            invoke(app, 0, r["n"], 2, tmp / (r["name"] + "_bucket"))
    results = []
    for row in schedule():
        layout, flip = row["shape"], row["flip"]
        app = tmp / row["a"] / "app"
        ns, peaks = [0, 0], [0, 0]
        for side in (flip, 1 - flip):
            order = row["b"] if side else "shuffle"
            f = tmp / (layout + order + "_bucket")
            ns[side], peaks[side] = invoke(app, 0, *CASES[layout], f)
        results.append(dict(row, ns_a=ns[0], ns_b=ns[1], peak_a=peaks[0], peak_b=peaks[1]))
    root.mkdir()
    write(root / "builds.csv", builds)
    write(root / "inputs.csv", data)
    write(root / "timing.csv", results)
    (root / "env.json").write_text(json.dumps(env, indent=2) + "\n")


def report(root):
    for key, row in zip(MODES, read(root / "builds.csv"), strict=True):
        cc, algorithm, mode, entry = reference(key)
        assert row["key"] == key and row["body"] == entry["body"]
    print_summary(validate(root, schedule(), ROUNDS, SEED, shapes=CASES, fixtures=fixtures))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--run", type=Path)
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    if args.run:
        with tempfile.TemporaryDirectory() as tmp:
            bench(args.run, Path(tmp))
    report(args.run or HERE / "facts-order")
