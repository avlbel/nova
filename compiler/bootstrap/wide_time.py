"""Compare old and current command latency on the common set, including IR."""

from argparse import ArgumentParser
import csv
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
from random import Random
from statistics import median
import subprocess as sp
import sys
import tempfile

import host
import node_study
from snapshot_time import inputs, METER
from wide_check import baseline, BASE, HERE

ROUNDS, SEED = 96, 2801
KEYS = ("before", "after")
FLAGS = {"check": ("--check",), "ir": ("--emit-c", "--opt-ir")}
HEADER = "order round name mode key ns kib digest".split()


def schedule(texts, rounds):
    for order in ("ab", "ba"):
        rng = Random(SEED)
        for turn in range(rounds):
            pairs = [(name, mode) for name in texts for mode in FLAGS]
            rng.shuffle(pairs)
            for name, mode in pairs:
                keys = list(KEYS)
                rng.shuffle(keys)
                for key in keys if order == "ab" else reversed(keys):
                    yield order, turn, name, mode, key


def measure(root, key, mode, data):
    folder = root / key
    (folder / "sample.nova").write_bytes(data)
    cmd = [root / "meter", root / "point", sys.executable, "-S", "nova01.py",
           "--library", *FLAGS[mode], "--diagnostics=json", "sample.nova"]
    p = sp.run(cmd, cwd=folder, env=os.environ, capture_output=True, timeout=60)
    if p.returncode:
        assert p.returncode == 1 and not p.stdout, (key, p.stderr[-500:])
        assert json.loads(p.stderr)["code"].startswith("E_")
    else:
        assert not p.stderr and bool(p.stdout) == (mode == "ir")
    ns, kib = map(int, (root / "point").read_text().split())
    assert ns > 0 and kib > 0
    return (p.returncode, p.stdout, p.stderr), ns, kib


def digest(reply):
    status, stdout, stderr = reply
    return sha256(bytes([status]) + len(stdout).to_bytes(8, "little") + stdout + stderr).hexdigest()


def run(root, save, rounds, *, revision=BASE, corpus=inputs):
    assert os.environ["PYTHONHASHSEED"] == "0" and os.sched_getaffinity(0) == {0}
    assert not save.exists()
    sp.run(["gcc", "-O2", "-std=c11", METER, "-o", root / "meter"], check=True)
    baseline(root / "before", revision)
    host.build(root / "after", None)
    builds = {key: node_study.hashes(root / key) for key in KEYS}
    docs, answers = {}, {}
    texts = corpus()
    for name, data in texts.items():
        doc = docs[name] = dict(size=len(data), sha256=sha256(data).hexdigest())
        for mode in FLAGS:
            a, b = [measure(root, key, mode, data)[0] for key in KEYS]
            assert a == b, (name, mode)
            answers[name, mode] = a
            doc[mode] = [a[0], digest(a)]
    git = ["git", "-C", HERE, "rev-parse", "HEAD"]
    meta = dict(cpu=[0], platform=platform.platform(), python=sys.version.split()[0],
                builds=builds, base=revision, revision=sp.check_output(git, text=True).strip(),
                meter=sha256(METER.read_bytes()).hexdigest(), seed=SEED, rounds=rounds, docs=docs)
    save.mkdir()
    (save / "host.json").write_text(json.dumps(meta, indent=2) + "\n")
    with (save / "run.csv").open("x", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(HEADER)
        last = None
        for order, turn, name, mode, key in schedule(texts, rounds):
            if last != (order, turn):
                last = order, turn
                out.flush()
                print(*last, flush=True)
            reply, ns, kib = measure(root, key, mode, texts[name])
            assert reply == answers[name, mode], (name, mode, key)
            writer.writerow((order, turn, name, mode, key, ns, kib, digest(reply)[:16]))


def read(save, rounds, *, revision=BASE, corpus=inputs):
    texts = corpus()
    meta = json.loads((save / "host.json").read_text())
    assert meta["base"] == revision and meta["cpu"] == [0]
    assert meta["seed"] == SEED and meta["rounds"] == rounds
    assert meta["meter"] == sha256(METER.read_bytes()).hexdigest()
    assert list(meta["docs"]) == list(texts) and tuple(meta["builds"]) == KEYS
    for files in meta["builds"].values():
        assert "nova01.py" in files
        assert all(len(bytes.fromhex(value)) == 32 for value in files.values())
    a, b = meta["builds"].values()
    assert a.keys() == b.keys() and a["compiler01.py"] != b["compiler01.py"]
    for name, data in texts.items():
        doc = meta["docs"][name]
        assert doc["size"] == len(data) and doc["sha256"] == sha256(data).hexdigest()
        for mode in FLAGS:
            status, sha = doc[mode]
            assert status in (0, 1) and len(bytes.fromhex(sha)) == 32
            if not status and mode == "check":
                assert sha == digest((0, b"", b""))
    points = {}
    with (save / "run.csv").open() as f:
        rows = csv.reader(f)
        assert next(rows) == HEADER
        for event, row in zip(schedule(texts, rounds), rows, strict=True):
            order, turn, name, mode, key, ns, kib, sha = row
            assert event == (order, int(turn), name, mode, key) and event not in points
            assert sha == meta["docs"][name][mode][1][:16] and int(ns) > 0 and int(kib) > 0
            points[event] = int(ns), int(kib)
    return list(texts), points


def report(save, rounds, *, revision=BASE, corpus=inputs):
    texts, points = read(save, rounds, revision=revision, corpus=corpus)
    print("counts", len(points), len(texts), rounds)
    failures = 0
    for mode in FLAGS:
        for i, field in enumerate(("time", "rss")):
            both = set(texts)
            for order in ("ab", "ba"):
                ratios = {}
                for name in texts:
                    rows = [tuple(points[order, turn, name, mode, k][i] for k in KEYS)
                            for turn in range(rounds)]
                    ratios[name] = median(new / old for old, new in rows)
                group = median(ratios.values())
                failures += group > 1.05
                print(mode, field, order, f"{group:.5f}", f"{min(ratios.values()):.5f}",
                      f"{max(ratios.values()):.5f}", max(ratios, key=ratios.get))
                worse = {k for k, v in ratios.items() if v > 1.10}
                for name in sorted(worse):
                    print("over", mode, field, order, name, f"{ratios[name]:.5f}")
                both.intersection_update(worse)
            failures += len(both)
    print("group or repeated", failures)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser(description=__doc__)
    mode = opt.add_mutually_exclusive_group(required=True)
    mode.add_argument("--new", type=Path)
    mode.add_argument("--match", type=Path)
    opt.add_argument("--pilot", action="store_true")
    args = opt.parse_args()
    count = 1 if args.pilot else ROUNDS
    if args.new:
        with tempfile.TemporaryDirectory() as work:
            run(Path(work), args.new, count)
    report(args.new or args.match, count)
