"""Time the Nova pass with the B3 tables retained, separately from the host."""

from argparse import ArgumentParser
import csv
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
from random import Random
from statistics import median, quantiles
import struct
import subprocess as sp
import sys
import tempfile
from time import perf_counter_ns

import bind_check as b
from bind_ref import Reference
import subset
import verify as v

KEYS = ("gcc", "gcc-ir", "clang", "clang-ir")
SEED = 2417
FIELDS = "case order round key tokens high reps ns peak_kib digest".split()


def inputs():
    yield "self", b.program()
    template = """fn adjust_NUM(x: usize, k: usize, flag: bool) -> usize {
    var y = x
    if flag {
        let d = k / 2
        if d > 0 {
            let z = d % 13
            y = y + z
        }
    } else {
        let d = k % 5
        if x > d {
            y = x - d
        }
    }
    return y
}
"""
    for count in (64, 128, 256, 512):
        yield (
            str(count),
            "".join(template.replace("NUM", f"{i:04}") for i in range(count)),
        )


def schedule(names, rounds):
    rng = Random(SEED)
    parts = []
    for r in range(rounds):
        names = list(names)
        rng.shuffle(names)
        for name in names:
            keys = list(KEYS)
            rng.shuffle(keys)
            parts.append((name, r, keys))
    for label in ("ab", "ba"):
        for name, r, keys in parts:
            for k in keys if label == "ab" else reversed(keys):
                yield name, label, r, k


def spec(source):
    table = Reference(source).targets
    data = source.encode()
    n = len(table)
    reps = max(8, 4000000 // n)
    expected = sha256(struct.pack(f"<{n}Q", *table)).hexdigest()
    request = b.REQ.pack(len(data), n, n) + data + struct.pack("<Q", reps)
    return n, reps, expected, request


def compile_one(root, key):
    src = root / "binder.nova"
    cc = key.split("-")[0]
    flags = ["--opt-ir"] if key.endswith("-ir") else []
    t = perf_counter_ns()
    sp.run(
        [
            sys.executable,
            "-S",
            v.HERE.parent / "nova01.py",
            "--library",
            "--emit-c",
            *flags,
            src,
            "-o",
            root / "lexer.c",
        ],
        check=True,
    )
    sp.run(
        [
            cc,
            *v.FLAGS,
            "-DBIND_TIME",
            "-I",
            root,
            v.HERE / "bind_probe.c",
            "-o",
            root / key,
        ],
        check=True,
    )
    return dict(
        ns=perf_counter_ns() - t,
        size=(root / key).stat().st_size,
        cc=sp.check_output([cc, "--version"], text=True).splitlines()[0],
        c=sha256((root / "lexer.c").read_bytes()).hexdigest(),
    )


def point(exe, info):
    n, reps, want, request = info
    data = sp.check_output([exe], input=request, timeout=30)
    elapsed, peak = struct.unpack_from("<2Q", data)
    status, at, used, high = b.OUT.unpack_from(data, 16)
    values = data[16 + b.OUT.size :]
    digest = sha256(values).hexdigest()
    assert (status, at, used) == (0, n - 1, n) and 0 < high <= n and digest == want
    return n, high, reps, elapsed, peak, digest


def run(root, save, rounds):
    cpu = sorted(os.sched_getaffinity(0))
    assert len(cpu) == 1
    docs = dict(inputs())
    for text in docs.values():
        subset.check(text)
    cases = {k: spec(t) for k, t in docs.items()}
    (root / "binder.nova").write_text(docs["self"])
    meta = dict(
        cpu=cpu,
        platform=platform.platform(),
        rounds=rounds,
        seed=SEED,
        revision=sp.check_output(
            ["git", "-C", v.HERE, "rev-parse", "HEAD"], text=True
        ).strip(),
        build={k: compile_one(root, k) for k in KEYS},
        docs={k: sha256(t.encode()).hexdigest() for k, t in docs.items()},
    )
    save.mkdir()
    (save / "host.json").write_text(json.dumps(meta, indent=2) + "\n")
    with (save / "run.csv").open("x") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(FIELDS)
        for name, label, r, key in schedule(cases, rounds):
            writer.writerow([name, label, r, key, *point(root / key, cases[name])])


def match(folder, rounds):
    meta = json.loads((folder / "host.json").read_text())
    assert meta["seed"] == SEED and meta["rounds"] == rounds
    docs = dict(inputs())
    assert meta["docs"] == {k: sha256(t.encode()).hexdigest() for k, t in docs.items()}
    cases = {k: spec(t) for k, t in docs.items()}
    high_water = {}
    points = {}
    with (folder / "run.csv").open() as f:
        reader = csv.reader(f)
        assert next(reader) == FIELDS
        for row, expected in zip(reader, schedule(cases, rounds), strict=True):
            assert row[:4] == list(map(str, expected)) and len(row) == len(FIELDS)
            name, label, r, key = expected
            n, high, reps, ns, peak = map(int, row[4:9])
            assert (n, reps, row[9]) == cases[name][:3] and ns > 0 and peak > 0
            assert 0 < high <= n and high_water.setdefault(name, high) == high
            points.setdefault((name, label, key), []).append((ns / reps, peak))
    print("case order key tokens high median_us ns_per_token q1_us q3_us peak_kib")
    times = {}
    for name in cases:
        for label in ("ab", "ba"):
            for key in KEYS:
                times_ns, peaks = zip(*points[name, label, key])
                n = cases[name][0]
                t = times[name, label, key] = median(times_ns)
                lo, _, hi = (
                    quantiles(times_ns, method="inclusive") if rounds > 1 else (t, t, t)
                )
                print(
                    name,
                    label,
                    key,
                    n,
                    high_water[name],
                    round(t / 1000, 3),
                    round(t / n, 3),
                    round(lo / 1000, 3),
                    round(hi / 1000, 3),
                    median(peaks),
                )
    for key in KEYS:
        print(
            "512/64",
            key,
            *(
                round(times["512", label, key] / times["64", label, key], 3)
                for label in ("ab", "ba")
            ),
        )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    group = opt.add_mutually_exclusive_group(required=True)
    group.add_argument("--new", type=Path)
    group.add_argument("--match", type=Path)
    opt.add_argument("--small", action="store_true")
    args = opt.parse_args()
    count = 1 if args.small else 24
    if args.new:
        with tempfile.TemporaryDirectory() as work:
            run(Path(work), args.new, count)
    match(args.new or args.match, count)
