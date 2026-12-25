"""Paired process cost of inspection text and structured packets."""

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

import node_study
import reply_check as c
from snapshot_time import METER

SEED, ROUNDS = 2811, 96
KEYS = ("single", "plain", "compact", "batch", "series", "objects")
HEADER = "order round group key ns kib bytes digest".split()


def inputs():
    groups = c.groups()
    work = {k: v[:1] for k, v in groups.items()}
    work.update({k + "8": v[:8] for k, v in groups.items()})
    work["mixed"] = [v[i] for i in range(4) for v in groups.values()]
    work["large"] = ["lib1024.nova"]
    work["large4"] = work["large"] * 4
    files = {path: doc.encode() for _, path, doc in c.texts()}
    files["lib1024.nova"] = node_study.sources()[0]["lib1024"]
    return work, {name: sha256(files[name]).hexdigest() for paths in work.values() for name in paths}


def schedule(groups, rounds):
    for order in ("ab", "ba"):
        rng = Random(SEED)
        for turn in range(rounds):
            names = list(groups)
            rng.shuffle(names)
            for name in names:
                keys = list(KEYS)
                rng.shuffle(keys)
                for key in keys if order == "ab" else reversed(keys):
                    yield order, turn, name, key


def measure(root, key, names):
    folder = root / ("before" if key in ("single", "batch") else "after")
    commands = []
    if key in KEYS[:3]:
        for name in names:
            args = c.single("inspect", name)
            if key == "compact":
                args.insert(1, "--compact-json")
            commands.append(args)
    else:
        commands.append(["series.py", c.MODES[key == "objects"], *names])
    time, peak, responses = 0, 0, []
    for args in commands:
        cmd = [root / "meter", root / "point", sys.executable, "-S", *args]
        p = sp.run(cmd, cwd=folder, env=c.ENV, capture_output=True, timeout=90)
        ns, kib = map(int, (root / "point").read_text().split())
        assert ns > 0 and kib > 0 and p.returncode in (0, 1)
        time += ns
        peak = max(peak, kib)
        responses.append((p.returncode, p.stdout, p.stderr))
    return responses, time, peak


def restore(key, names, data):
    if key in KEYS[3:]:
        (status, out, err), = data
        assert status == 0 and not err
        return c.decode(out, key == "objects")
    replies = []
    for name, (status, out, err) in zip(names, data, strict=True):
        assert status == bool(err) and status != bool(out)
        text = out.decode()
        if text and key == "compact":
            text = c.restore(json.loads(text), "stdout")
        replies.append(dict(source=name, status=status, stdout=text, stderr=err.decode()))
    return replies


def result(data):
    h = sha256()
    size = 0
    for status, out, err in data:
        h.update(bytes([status]))
        for stream in (out, err):
            size += len(stream)
            h.update(len(stream).to_bytes(8, "little"))
            h.update(stream)
    return [size, h.hexdigest()]


def run(root, save, rounds, lab):
    assert os.environ["PYTHONHASHSEED"] == "0" and os.sched_getaffinity(0) == {0}
    assert not save.exists()
    sp.run(["gcc", "-O2", "-std=c11", METER, "-o", root / "meter"], check=True)
    before, after = c.install(root, lab)
    groups, files = inputs()
    builds, expected, replies = {}, {}, {}
    for folder in (before, after):
        builds[folder.name] = {k: v for k, v in node_study.hashes(folder).items()
                               if k.endswith((".py", ".h"))}
        (folder / "lib1024.nova").write_bytes(node_study.sources()[0]["lib1024"])
        for name, digest in files.items():
            assert sha256((folder / name).read_bytes()).hexdigest() == digest
    for name, paths in groups.items():
        answers = {}
        for key in KEYS:
            p, _, _ = measure(root, key, paths)
            replies[name, key] = p
            answers[key] = result(p)
            rows = restore(key, paths, p)
            if key == "single":
                reference = rows
            assert rows == reference and [r["source"] for r in rows] == paths
        assert answers["plain"] == answers["single"] and answers["series"] == answers["batch"]
        expected[name] = answers
    git = ["git", "-C", c.HERE, "rev-parse", "HEAD"]
    meta = dict(cpu=[0], platform=platform.platform(), python=sys.version.split()[0],
                builds=builds, base=c.BASE, revision=sp.check_output(git, text=True).strip(),
                meter=sha256(METER.read_bytes()).hexdigest(), seed=SEED, rounds=rounds,
                groups=groups, files=files, replies=expected)
    save.mkdir()
    (save / "host.json").write_text(json.dumps(meta, indent=2) + "\n")
    with (save / "run.csv").open("x", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(HEADER)
        last = None
        for order, turn, name, key in schedule(groups, rounds):
            if last != (order, turn):
                last = order, turn
                out.flush()
                print(*last, flush=True)
            data, ns, kib = measure(root, key, groups[name])
            assert data == replies[name, key], (name, key)
            size, digest = result(data)
            writer.writerow((order, turn, name, key, ns, kib, size, digest[:16]))


def read(save, rounds):
    groups, files = inputs()
    meta = json.loads((save / "host.json").read_text())
    assert meta["base"] == c.BASE and meta["cpu"] == [0]
    assert meta["seed"] == SEED and meta["rounds"] == rounds
    assert meta["meter"] == sha256(METER.read_bytes()).hexdigest()
    assert meta["groups"] == groups and meta["files"] == files
    a, b = meta["builds"]["before"], meta["builds"]["after"]
    assert a.keys() == b.keys()
    assert {k for k in a if a[k] != b[k]} == {
        "nova01.py", "series.py", "partial01.py", "llvm_backend01/backend.py"}
    for name in groups:
        table = meta["replies"][name]
        assert list(table) == list(KEYS)
        assert table["single"] == table["plain"] and table["batch"] == table["series"]
    points = {}
    with (save / "run.csv").open() as f:
        rows = csv.reader(f)
        assert next(rows) == HEADER
        for event, row in zip(schedule(groups, rounds), rows, strict=True):
            order, turn, name, key, ns, kib, size, sha = row
            assert event == (order, int(turn), name, key) and event not in points
            n, digest = meta["replies"][name][key]
            assert int(size) == n > 0 and digest[:16] == sha and len(bytes.fromhex(digest)) == 32
            assert int(ns) > 0 and int(kib) > 0
            points[event] = int(ns), int(kib)
    return groups, points


def report(save, rounds):
    groups, points = read(save, rounds)
    print("counts", len(points), 6 * rounds * (sum(map(len, groups.values())) + len(groups)))
    failures = 0
    for old, new in (("single", "plain"), ("batch", "series"), ("single", "compact"),
                     ("batch", "objects"), ("compact", "objects")):
        limit, individual = (1.05, 1.10) if new in ("plain", "series") else (1.10, 1.20)
        for i, field in enumerate(("time", "rss")):
            both = set(groups)
            for order in ("ab", "ba"):
                medians = {}
                for name in groups:
                    medians[name] = median(points[order, t, name, new][i] /
                                           points[order, t, name, old][i] for t in range(rounds))
                group = median(medians.values())
                print(old, new, field, order, f"{group:.5f}", f"{min(medians.values()):.5f}",
                      f"{max(medians.values()):.5f}", max(medians, key=medians.get))
                if old != "compact":
                    failures += group > limit
                    worse = {k for k, v in medians.items() if v > individual}
                    for name in sorted(worse):
                        print("over", new, field, order, name, f"{medians[name]:.5f}")
                    both.intersection_update(worse)
            if old != "compact":
                failures += len(both)
    print("group or repeated", failures)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    mode = opt.add_mutually_exclusive_group(required=True)
    mode.add_argument("--new", type=Path)
    mode.add_argument("--match", type=Path)
    opt.add_argument("--pilot", action="store_true")
    opt.add_argument("--lab", type=Path)
    args = opt.parse_args()
    count = 1 if args.pilot else ROUNDS
    if args.new:
        with tempfile.TemporaryDirectory() as work:
            run(Path(work), args.new, count, args.lab)
    report(args.new or args.match, count)
