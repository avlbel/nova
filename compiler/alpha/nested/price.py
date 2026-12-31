"""One-shot B4 costs on equal replies, plus absolute observations for 256x2."""
from argparse import ArgumentParser
import csv
from collections import defaultdict
from itertools import product
import json
import os
from pathlib import Path
from random import Random
from statistics import median
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

from replay import HERE
from loan_cost import environment, sample, stamp, FLAG

ROOT = Path(__file__).resolve().parent
SEEDS = (31531, 31532)
CC = ("gcc", "clang")
COMMANDS = ("check", "emit")
NAMES = ("wc", "flat", "generator", "bad", "large")
HEADER = "seed round cc command input pair order a_ns b_ns a_kib b_kib".split()
ROUNDS = 128


def schedule():
    for seed in SEEDS:
        rng = Random(seed)
        blocks = [[] for _ in range(ROUNDS)]
        for cc, cmd, name in product(CC, COMMANDS, NAMES):
            for pair in (("BB",) if name == "large" else ("AA", "AB")):
                orders = ["AB", "BA"] * (ROUNDS // 2)
                rng.shuffle(orders)
                for i, order in enumerate(orders):
                    blocks[i].append((seed, i, cc, cmd, name, pair, order))
        for block in blocks:
            rng.shuffle(block)
            yield from block


def examples():
    lab = ROOT.parent
    large = sp.check_output([sys.executable, "-EBS", ROOT/"stages.py", "--large"])
    return dict(wc=(lab/"wc.nova").read_bytes(),
                flat=(lab/"library/decimal.nova").read_bytes() + (lab/"example/compare.nova").read_bytes(),
                bad=b"fn f() { x = 1 }", large=large)


def binaries(kits):
    files = {}
    for family, cc, cmd in product(("owner", "wide"), CC, COMMANDS):
        path = f"{family}-{cc}/{cmd}"
        files[path] = stamp((kits/path).read_bytes())
        if family == "wide":
            assert files[path][1]+"  "+cmd in (ROOT/f"wide/{cc}.txt").read_text().splitlines()
    return files


def prepare(root, kits, docs):
    assert set(docs) == set(NAMES)
    for name, raw in docs.items():
        (root/name).write_bytes(raw)
    answers = {}
    for cc, cmd, name in product(CC, COMMANDS, NAMES):
        for family in (("wide",) if name == "large" else ("owner", "wide")):
            args = [kits/f"{family}-{cc}"/cmd]
            if cmd == "emit":
                args.append(FLAG)
            p = sp.run(args, input=docs[name], capture_output=True, timeout=30)
            assert p.returncode == (2 if name == "bad" else 0)
            assert bool(p.stderr) == (name == "bad")
            assert bool(p.stdout) == (cmd == "emit" and name != "bad")
            reply = p.returncode, p.stdout, p.stderr
            assert answers.setdefault(cmd+"-"+name, reply) == reply
    return answers


def collect(folder, kits):
    meta = environment()
    assert meta["cpu"] == [0]
    meta["revision"] = sp.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    meta["builds"] = binaries(kits)
    docs = examples()
    gen = (kits/"wide-gcc/generator.nova").read_bytes()
    assert gen == (kits/"wide-clang/generator.nova").read_bytes()
    assert stamp(gen)[1]+"  generator.nova" in (ROOT/"wide/gcc.txt").read_text().splitlines()
    docs["generator"] = gen
    meta["inputs"] = {name: stamp(raw) for name, raw in docs.items()}
    folder.mkdir()
    raw = folder/"raw.csv"
    with TemporaryDirectory() as work:
        root = Path(work)
        sp.run(["gcc", "-std=c11", "-O2", "driver_meter.c", "-o", root/"meter"],
               cwd=HERE, check=True)
        meta["meter"] = stamp((root/"meter").read_bytes())
        answers = prepare(root, kits, docs)
        meta["answers"] = {k: [rc, stamp(out), stamp(err)] for k, (rc, out, err) in answers.items()}
        with raw.open("x", newline="") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(HEADER)
            for key in schedule():
                _, i, cc, cmd, name, pair, order = key
                if i == 0:
                    assert os.sched_getaffinity(0) == {0}
                points = {}
                for side in order:
                    family = "owner" if pair["AB".index(side)] == "A" else "wide"
                    args = (FLAG,) if cmd == "emit" else ()
                    ns, rss, got = sample(root, kits/f"{family}-{cc}"/cmd, root/name, args)
                    assert got == answers[cmd+"-"+name], key
                    points[side] = ns, rss
                (a, x), (b, y) = points["A"], points["B"]
                writer.writerow((*key, a, b, x, y))
        assert all((root/name).read_bytes() == text for name, text in docs.items())
        assert meta["meter"] == stamp((root/"meter").read_bytes())
    assert meta["builds"] == binaries(kits) and os.sched_getaffinity(0) == {0}
    meta["raw"] = stamp(raw.read_bytes())
    (folder/"manifest.json").write_text(json.dumps(meta, indent=1, sort_keys=True)+"\n")


def load(folder):
    meta = json.loads((folder/"manifest.json").read_bytes())
    raw = folder/"raw.csv"
    assert meta["cpu"] == [0] and meta["raw"] == stamp(raw.read_bytes())
    assert set(meta["inputs"]) == set(NAMES)
    for name, data in examples().items():
        assert meta["inputs"][name] == stamp(data)
    for cmd, name in product(COMMANDS, NAMES):
        status, out, err = meta["answers"][cmd+"-"+name]
        assert status == (2 if name == "bad" else 0)
        assert (out != stamp(b"")) == (name != "bad" and cmd == "emit")
        assert (err != stamp(b"")) == (name == "bad")
    assert meta["inputs"]["generator"][1]+"  generator.nova" in (ROOT/"wide/gcc.txt").read_text().splitlines()
    for cc, cmd in product(CC, COMMANDS):
        assert meta["builds"][f"wide-{cc}/{cmd}"][1]+"  "+cmd in (
            ROOT/f"wide/{cc}.txt").read_text().splitlines()
    groups = defaultdict(list)
    with raw.open(newline="") as stream:
        reader = csv.reader(stream)
        assert next(reader) == HEADER
        for key, row in zip(schedule(), reader, strict=True):
            assert row[:7] == list(map(str, key))
            a, b, x, y = map(int, row[7:])
            assert min(a, b) > 0 and min(x, y) >= 0
            seed, _, cc, cmd, name, pair, order = key
            groups[seed, cc, cmd, name, pair].append((order, a, b, x, y))
    return groups


def assess(pair, points):
    assert len(points) == ROUNDS
    for side in ("AB", "BA"):
        assert sum(order == side for order, *_ in points) == ROUNDS//2
    ratios = [median(b/a for order, a, b, _, _ in points if direction == "all" or direction == order)
              for direction in ("all", "AB", "BA")]
    _, *cols = zip(*points)
    a, b, x, y = map(median, cols)
    peak = max(max(col) for col in cols[2:])
    errors = []
    if pair == "AB":
        errors.extend(name for name, value in zip(("time", "AB", "BA"), ratios) if value > 1.10)
    elif not 0.95 <= ratios[0] <= 1.05:
        errors.append("noise")
    if min(min(col) for col in cols[2:]) == 0:
        errors.append("missing")
    if y > 1.10*x or peak > 65536:
        errors.append("rss")
    return (a, b, *ratios, x, y, peak), errors


def report(folder):
    groups = load(folder)
    print("seed cc command input pair a_ns b_ns ratio AB BA a_kib b_kib peak_kib gate")
    failed = 0
    for key, points in sorted(groups.items()):
        numbers, errors = assess(key[-1], points)
        print(*key, *(f"{v:.6f}" if 2 <= i <= 4 else str(v) for i, v in enumerate(numbers)), ",".join(errors) or "ok")
        failed += bool(errors)
    print("groups", len(groups), "pairs", sum(map(len, groups.values())), "failed", failed)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("folder", type=Path)
    opt.add_argument("--collect", type=Path, metavar="KITS")
    args = opt.parse_args()
    if args.collect:
        collect(args.folder, args.collect.resolve())
    report(args.folder)
