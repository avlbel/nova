"""Repeat only the preselected B4 transitions, with byte-identical controls."""

from argparse import ArgumentParser
import csv
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import shutil
from statistics import median, quantiles
import subprocess as sp
import sys
import tempfile

import tree_time as t

BUILD = ("python", "readers", "forward", "push-clang", "places-clang")
DUP = {"repeat1": "readers", "same-clang": "push-clang"}
KEYS = (*BUILD, *DUP)
DOCS = ("early", "bad4096", "self")
ROUNDS = 64
PAIRS = (
    ("forward", "readers"),
    ("forward", "repeat1"),
    ("repeat1", "readers"),
    ("places-clang", "push-clang"),
    ("places-clang", "same-clang"),
    ("same-clang", "push-clang"),
    ("readers", "python"),
    ("repeat1", "python"),
)


def sources():
    texts = t.inputs(t.WITH_ARRAYS)
    return {name: texts[name].encode() for name in DOCS}


def sha(data):
    return sha256(data).hexdigest()


def fingerprint(folder):
    files = sorted(folder.glob("*.py"))
    data = b"".join(
        p.name.encode() + b"\0" + bytes.fromhex(sha(p.read_bytes())) for p in files
    )
    binaries = list(folder.glob("*.so"))
    assert files and len(binaries) == (folder.name != "python")
    return dict(
        python=sha(data), extension=sha(binaries[0].read_bytes()) if binaries else None
    )


def run(root, save, rounds):
    cpu = sorted(os.sched_getaffinity(0))
    assert len(cpu) == 1
    env = dict(
        platform=platform.platform(),
        cpu=cpu,
        python=sys.version.split()[0],
        versions=[
            sp.check_output([cc, "--version"], text=True).splitlines()[0]
            for cc in ("gcc", "clang")
        ],
        revision=sp.check_output(
            ["git", "-C", t.v.HERE, "rev-parse", "HEAD"], text=True
        ).strip(),
        build=list(t.install(root, BUILD)),
        seed=t.ht.SEED,
        rounds=rounds,
        docs={},
    )
    for key, base in DUP.items():
        shutil.copytree(root / base, root / key)
    env["units"] = {key: fingerprint(root / key) for key in KEYS}
    for key, base in DUP.items():
        assert env["units"][key] == env["units"][base]
    docs = sources()
    for name, src in docs.items():
        entry = env["docs"][name] = dict(size=len(src), source=sha(src))
        for key in KEYS:
            folder = root / key
            (folder / "sample.nova").write_bytes(src)
            for phase in ("hot", "cli"):
                result = t.measure(folder, phase, name, len(src))[3]
                assert entry.setdefault(phase, result) == result
    save.mkdir()
    (save / "host.json").write_text(json.dumps(env, indent=2) + "\n")
    with (save / "run.csv").open("x", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(t.FIELDS)
        for phase, order, r, name, key in t.ht.schedule(docs, rounds, KEYS):
            folder = root / key
            src = docs[name]
            (folder / "sample.nova").write_bytes(src)
            row = t.measure(folder, phase, name, len(src))
            assert row[3] == env["docs"][name][phase]
            writer.writerow((phase, order, r, name, key, *row))


def verify(save, rounds):
    env = json.loads((save / "host.json").read_text())
    assert len(env["cpu"]) == 1 and (env["seed"], env["rounds"]) == (t.ht.SEED, rounds)
    assert list(env["units"]) == list(KEYS)
    assert [row[0] for row in env["build"]] == list(BUILD)
    for key, base in DUP.items():
        assert env["units"][key] == env["units"][base]
    original = json.loads((t.v.HERE / "array-results/host.json").read_text())
    docs = sources()
    for name, src in docs.items():
        entry = env["docs"][name]
        assert entry["size"] == len(src) and entry["source"] == sha(src)
        assert entry == original["docs"][name]
    data = {}
    with (save / "run.csv").open() as f:
        reader = csv.reader(f)
        assert next(reader) == t.FIELDS
        for job, row in zip(t.ht.schedule(docs, rounds, KEYS), reader, strict=True):
            phase, _, _, name, key = job
            assert row[:5] == list(map(str, job)) and len(row) == len(t.FIELDS)
            reps, ns, rss = map(int, row[5:8])
            assert reps == t.reps(phase, len(docs[name])) and ns > 0 and rss > 0
            assert row[8] == env["docs"][name][phase]
            raw, adapter = map(int, row[9:])
            if phase == "hot" and key != "python":
                assert raw > 0 and adapter > 0
            else:
                assert raw == adapter == 0
            data[job] = ns / reps
    for new, old in PAIRS[:6]:
        print("same files", new, old, env["units"][new] == env["units"][old])
    print("phase name order pair q1 median q3 wins")
    for phase in ("hot", "cli"):
        for name in DOCS:
            for order in ("ab", "ba"):
                for new, old in PAIRS:
                    ratios = [
                        data[phase, order, r, name, new]
                        / data[phase, order, r, name, old]
                        for r in range(rounds)
                    ]
                    q = (
                        quantiles(ratios, n=4, method="inclusive")
                        if rounds > 1
                        else ratios * 3
                    )
                    assert q[1] == median(ratios)
                    print(
                        phase,
                        name,
                        order,
                        new + "/" + old,
                        *(round(x, 5) for x in q),
                        sum(x < 1 for x in ratios),
                    )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    mode = opt.add_mutually_exclusive_group(required=True)
    mode.add_argument("--new", type=Path)
    mode.add_argument("--match", type=Path)
    opt.add_argument("--small", action="store_true")
    args = opt.parse_args()
    rounds = 1 if args.small else ROUNDS
    if args.new:
        with tempfile.TemporaryDirectory() as work:
            run(Path(work), args.new, rounds)
    verify(args.match or args.new, rounds)
