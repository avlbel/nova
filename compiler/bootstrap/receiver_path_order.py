"""Short B4 failure. Keep the two measurements in actual execution order."""
from argparse import ArgumentParser
import csv
from itertools import product
import json
import os
from pathlib import Path
from random import Random
from statistics import median, quantiles
import subprocess as sp
from tempfile import TemporaryDirectory

from loan_cost import HERE, TAGS, FLAG, check_stamp, clean, display, environment, sample, stamp
from receiver_path_cost import BASE, builds, error, failures, verify

SEEDS = {"first": 29081, "repeat": 29082}
ROUNDS = 2048
CASES = [*product(("check", "emit"), TAGS), ("one", "owner-clang"), ("sixteen", "owner-clang")]
FIELDS = "round name tag pair first_ns second_ns first_KiB second_KiB".split()
ORDERS = ("AA", "BB", "AB", "BA")
TEXT = dict(failures())["nested"]


def schedule(seed):
    rng = Random(seed)
    for i in range(ROUNDS):
        groups = CASES.copy()
        rng.shuffle(groups)
        for name, tag in groups:
            orders = list(ORDERS)
            rng.shuffle(orders)
            for pair in orders:
                yield i, name, tag, pair


def response(name, side):
    msg = error("nested", TEXT, side)
    if name in ("check", "emit"):
        return 2, b"", msg
    return 0, msg * {"one": 1, "sixteen": 16}[name], b""


def identity(revision):
    assert len(revision) == 40 and all(c in "0123456789abcdef" for c in revision)
    sp.run(["git", "merge-base", "--is-ancestor", BASE, revision], check=True, cwd=HERE)
    tree = sp.check_output(["git", "rev-parse", revision + ":compiler"], text=True, cwd=HERE).strip()
    replies = {}
    for (name, _), side in product(CASES, "AB"):
        code, out, err = response(name, side)
        replies[f"{name} {side}"] = [code, stamp(out), stamp(err)]
    return dict(base=BASE, revision=revision, compiler_tree=tree, builds=builds()[0],
                nested=stamp(TEXT), replies=replies, rounds=ROUNDS)


def prepare(root, paths, kits):
    cmds = {}
    for (name, tag), side in product(CASES, "AB"):
        kit = kits[tag, side]
        if name in ("one", "sixteen"):
            cmd = kit / "check-series", Path("/dev/null"), paths[:1] if name == "one" else paths
        else:
            cmd = kit / name, paths[0], (FLAG,) if name == "emit" else ()
        reply = response(name, side)
        assert sample(root, *cmd)[2] == reply
        cmds[name, tag, side] = cmd, reply
    return cmds


def measure(root, cmds, key):
    _, name, tag, order = key
    points = []
    for side in order:
        cmd, expected = cmds[name, tag, side]
        ns, rss, got = sample(root, *cmd)
        assert got == expected, (key, side, got)
        points.append((ns, rss))
    (a, x), (b, y) = points
    return *key, a, b, x, y


def collect(folder, roots, seed):
    rev = clean()
    refs = identity(rev)
    kits = verify(roots, refs["builds"])
    meta = environment()
    assert meta["cpu"] == [0]
    meta.update(seed=seed, artifacts=refs)
    folder.mkdir()
    raw = folder / "raw.csv"
    record = folder / "manifest.json"
    with TemporaryDirectory() as work:
        root = Path(work)
        sp.run(["gcc", "-std=c11", "-O2", "driver_meter.c", "-o", root / "meter"], cwd=HERE, check=True)
        meta["meter"] = stamp((root / "meter").read_bytes())
        paths = [root / f"nested{i}" for i in range(16)]
        for path in paths:
            path.write_bytes(TEXT)
        cmds = prepare(root, paths, kits)
        record.write_text(json.dumps(meta, indent=1) + "\n")
        with raw.open("x", newline="") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(FIELDS)
            for key in schedule(seed):
                writer.writerow(measure(root, cmds, key))
        assert meta["meter"] == stamp((root / "meter").read_bytes())
        assert all(path.read_bytes() == TEXT for path in paths)
    assert kits == verify(roots, refs["builds"]) and sorted(os.sched_getaffinity(0)) == [0]
    assert clean() == rev
    meta["raw"] = stamp(raw.read_bytes())
    record.write_text(json.dumps(meta, indent=1) + "\n")


def decode(reader, seed):
    assert next(reader) == FIELDS
    groups = {case: {p: [] for p in ORDERS} for case in CASES}
    for row, key in zip(reader, schedule(seed), strict=True):
        assert row[:4] == list(map(str, key))
        a, b, x, y = map(int, row[4:])
        assert a > 0 and b > 0 and x >= 0 and y >= 0
        assert row[4:] == list(map(str, (a, b, x, y)))
        i, name, tag, pair = key
        values = groups[name, tag][pair]
        assert len(values) == i
        values.append((a, b, x, y))
    assert len(groups) == 10 and all(len(g[p]) == ROUNDS for g in groups.values() for p in ORDERS)
    return groups


def read(folder, seed):
    meta = json.loads((folder / "manifest.json").read_text())
    assert set(meta) == set("cpu model system python libc cc seed artifacts meter raw".split())
    assert meta.pop("seed") == seed and meta["cpu"] == [0]
    assert meta["model"] and meta["system"].startswith("Linux-") and "x86_64" in meta["system"]
    assert meta["python"] and len(meta["cc"]) == len(meta["libc"]) == 2
    assert meta["artifacts"] == identity(meta["artifacts"]["revision"])
    check_stamp(meta["meter"])
    raw = folder / "raw.csv"
    assert meta.pop("raw") == stamp(raw.read_bytes())
    with raw.open(newline="") as stream:
        return meta, decode(csv.reader(stream), seed)


def stats(block):
    samples = {
        "AB": [b/a for a, b, _, _ in block["AB"]],
        "BA": [b/a for b, a, _, _ in block["BA"]],
        "AA": [y/x for x, y, _, _ in block["AA"]],
        "BB": [y/x for x, y, _, _ in block["BB"]],
    }
    samples["ratio"] = samples["AB"] + samples["BA"]
    for i, b, a in ((0, "BA", "AB"), (1, "AB", "BA")):
        for label, top, bottom in (("matched", b, a), ("self", "BB", "AA")):
            samples[label + str(i+1)] = [x[i] / y[i] for x, y in zip(block[top], block[bottom], strict=True)]
    m = {}
    for label, values in samples.items():
        p25, p50, p75 = quantiles(values, method="inclusive")
        m.update({label: p50, label + "_25": p25, label + "_75": p75,
                  label + "_below1": sum(v < 1 for v in values)})
    for side in "AB":
        points = [row[i::2] for pair in ORDERS for i in range(2) if pair[i] == side for row in block[pair]]
        wall, rss = zip(*points)
        m[side + "_ns"] = median(wall)
        m[side + "_missing"] = rss.count(0)
        m[side + "_peak"] = max(rss)
        m[side + "_KiB"] = median(rss) if min(rss) else None
    m["RSS_ratio"] = m["B_KiB"]/m["A_KiB"] if m["A_KiB"] and m["B_KiB"] else None
    return m


def flags(m):
    above = [k for k in ("ratio", "AB", "BA", "matched1", "matched2", "self1", "self2") if m[k] > 1.10]
    noise = [k for k in ("AA", "BB") if not .95 <= m[k] <= 1.05]
    memory = not m["RSS_ratio"] or m["RSS_ratio"] > 1.10 or max(m["A_peak"], m["B_peak"]) > 65536
    return ",".join(above + noise + (["RSS"] if memory else [])) or "-"


def repeated(runs):
    assert len(runs) == 2
    slower = [i for i in ("1", "2") if all(m[p+i] > 1.10 for m in runs for p in ("matched", "self"))]
    controls = [m[p] for m in runs for p in ("AA", "BB")]
    bias = "lower" if max(controls) < .95 else "higher" if min(controls) > 1.05 else "-"
    return ",".join(slower) or "-", bias


def report(parent, details):
    series = [read(parent / label, seed) for label, seed in SEEDS.items()]
    assert series[0][0] == series[1][0]
    headings = None
    for case in CASES:
        runs = [stats(groups[case]) for _, groups in series]
        if not headings:
            headings = list(runs[0]) if details else (
                "ratio AB BA AA BB matched1 matched2 self1 self2 A_ns B_ns A_KiB B_KiB "
                "A_peak B_peak A_missing B_missing RSS_ratio").split()
            print("seed name tag", *headings, "outside")
        for seed, m in zip(SEEDS.values(), runs, strict=True):
            print(seed, *case, *(display(m[k]) for k in headings), flags(m))
        print("repeated", *case, "slower_position", repeated(runs)[0], "second", repeated(runs)[1])


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    action = p.add_mutually_exclusive_group()
    action.add_argument("--new", type=Path)
    action.add_argument("--parent", type=Path, default=HERE / "receiver-path/order")
    p.add_argument("--kits", type=Path, nargs=2)
    p.add_argument("--details", action="store_true")
    args = p.parse_args()
    if not __debug__ or bool(args.new) != bool(args.kits):
        p.error("keep assertions, pair --new with --kits OLD NEW")
    if args.new:
        args.new.mkdir()
        roots = [r.resolve() for r in args.kits]
        for label, seed in SEEDS.items():
            collect(args.new / label, roots, seed)
    report(args.new or args.parent, args.details)
