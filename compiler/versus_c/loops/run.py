"""Portable and AVX2 loop IR vs compiler baseline and native controls."""

import csv
import hashlib
import random
import statistics
import struct
import subprocess as sp
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from nova01 import Compiler

ROUNDS = 21
SOURCE = (HERE / "work.nova").read_text()
BASE = ["nova", "portable", "avx2", "auto", "c", "cpp", "rust", "goose"]


def modes(op):
    return BASE + (["manual"] if op == 2 else ["scans"] if op >= 5 else [])


def build(d):
    apps = {}

    def call(*args):
        sp.run(args, check=True, cwd=HERE)

    def app(name, *args):
        apps[name] = d / name
        call("cc", "-O3", "-march=native", "-I", d, "driver.c", *args, "-o", apps[name])

    for name in ("nova", "portable", "avx2", "auto", "scans"):
        backend = name if name in ("portable", "avx2", "auto") else None
        c = Compiler(
            SOURCE, opt_ranges=True, opt_scans=name == "scans", loop_ir=backend
        )
        (d / "generated.h").write_text(c.build(True))
        if backend:
            assert len(c.info) == 7 and all("loop_ir" in e for e in c.info.values())
        app(name, "bridge.c")
        if name == "nova":
            lanes = [
                [i for i in range(8) if mask & (1 << i)] or [0] for mask in range(256)
            ]
            (d / "lanes.inc").write_text(
                "".join("{" + ",".join(map(str, row)) + "},\n" for row in lanes)
            )
            app("manual", "-DMANUAL", "bridge.c")
    app("c", "work.c")
    call(
        "g++",
        "-x",
        "c++",
        "-std=c++17",
        "-O3",
        "-march=native",
        "-c",
        "work.c",
        "-o",
        d / "cpp.o",
    )
    app("cpp", d / "cpp.o", "-lstdc++")
    call(
        "rustc",
        "--edition=2021",
        "-Copt-level=3",
        "-Ctarget-cpu=native",
        "--crate-type=staticlib",
        "work.rs",
        "-o",
        d / "rust.a",
    )
    app("rust", d / "rust.a", "-lm", "-ldl", "-pthread")
    call(
        "goose", "--standalone", "--header", d / "go.h", "-o", d / "go.c", "work.goose"
    )
    app("goose", "-DGOOSE", "bridge.c", d / "go.c", "-lm", "-ldl", "-pthread")
    return apps


def pack(xs):
    return struct.pack(f"<{len(xs)}i", *xs)


def cases():
    rng = random.Random(87418)
    n = 262147
    xs = [rng.randrange(-1000000, 1000000) * 2 for _ in range(n)]
    yield "scan_end", 0, pack(xs[:-1] + [17]), 16
    yield "scan_early", 0, pack(xs[:3] + [17] + xs[4:]), 100000
    yield "count", 1, pack(xs), 48
    for p in (1, 50, 99):
        yield (
            "filter_" + str(p),
            2,
            pack(
                [
                    (1 if rng.randrange(100) < p else -1) * rng.randrange(1, 2**30)
                    for _ in range(n)
                ]
            ),
            12,
        )
    yield "filter_runs", 2, pack([i if (i // 256) % 2 else -i for i in range(n)]), 12
    yield "map", 3, pack(xs), 16
    yield "max", 4, pack(xs), 16
    yield "byte_scan", 5, ("Путь к 東京 " * 50000 + "\n").encode(), 16
    yield "byte_count", 6, ("Путь к 東京\n" * 50000).encode(), 16
    yield "tiny_filter", 2, pack(xs[:13]), 100000

    # Additional inputs after the first pass. count_skew also informed the final counter width.
    yield "count_skew", 1, pack([-1 if i % 100 else 0 for i in range(n)]), 32
    yield "filter_31", 2, pack(xs[:31]), 100000
    yield "filter_33", 2, pack(xs[:33]), 100000
    yield "scan_miss", 0, pack(xs[:8193]), 256
    yield "byte_early", 5, b"abc\n" + b"z" * 1024, 100000

    # Held out through selection of the counter width.
    yield (
        "count_blocks",
        1,
        pack([(-1 if i // 37 % 2 else 1) * i for i in range(131107)]),
        64,
    )
    yield "filter_alt", 2, pack([(-1 if i % 2 else 1) * i for i in range(131107)]), 32


def expected(op, data):
    if op >= 5:
        r = len(data.partition(b"\n")[0]) if op == 5 else data.count(b"\n")
        return r, b""
    xs = [x for (x,) in struct.iter_unpack("<i", data)]
    if op == 0:
        return xs.index(17) if 17 in xs else len(xs), b""
    if op == 1:
        return sum(x >= 0 for x in xs), b""
    if op == 2:
        kept = [x for x in xs if x >= 0]
        return len(kept), pack(kept) + b"\xa5" * (len(data) - len(kept) * 4)
    if op == 3:
        return len(xs), pack([x + 7 for x in xs])
    return max(0, max(xs, default=0)), b""


def probes():
    rng = random.Random(950)
    for n in (0, 1, 7, 8, 9, 15, 16, 17, 31, 32, 33, 63, 64, 65, 257):
        for op in range(7):
            if op >= 5:
                yield op, ("雨" * n + "\nx\n").encode() if n % 2 else b"Z" * n
            else:
                xs = [
                    rng.choice([-2147483648, -1, 0, 1, 17, 2147483640])
                    for _ in range(n)
                ]
                yield op, pack(xs)


def invoke(app, op, data, reps=0):
    return sp.check_output(
        [app, str(op), str(len(data) if op >= 5 else len(data) // 4), str(reps)],
        input=data,
        timeout=20,
    )


def verify(apps, op, data):
    count, output = expected(op, data)
    for key in modes(op):
        if (
            key in apps
            and invoke(apps[key], op, data) != struct.pack("<Q", count) + output
        ):
            raise ValueError((op, key, data[:60], count))
    return count


def run(d):
    apps = build(d)
    for op, data in probes():
        verify(apps, op, data)
    print("verified", len(list(probes())), "probes", flush=True)
    rng = random.Random(1873)
    with (d / "results.csv").open("w") as f:
        out = csv.writer(f, lineterminator="\n")
        out.writerow(["case", "round", "mode", "reps", "total_ns", "peak_kib"])
        for name, op, data, reps in cases():
            count = verify(apps, op, data)
            ms = modes(op)
            for r in range(ROUNDS):
                for m in rng.sample(ms, len(ms)):
                    ns, kb, result = map(int, invoke(apps[m], op, data, reps).split())
                    if result != count:
                        raise ValueError((m, name, result, count))
                    out.writerow([name, r, m, reps, ns, kb])
            f.flush()
            print(name, "done", flush=True)
    (HERE / "results.csv").write_bytes((d / "results.csv").read_bytes())


def report():
    rows = list(csv.DictReader((HERE / "results.csv").read_text().splitlines()))
    total = 0
    for name, op, data, reps in cases():
        print(name, len(data), hashlib.sha256(data).hexdigest())
        t = {}
        for m in modes(op):
            g = [r for r in rows if r["case"] == name and r["mode"] == m]
            assert [(int(r["round"]), int(r["reps"])) for r in g] == [
                (r, reps) for r in range(ROUNDS)
            ]
            total += len(g)
            t[m] = [int(r["total_ns"]) / reps / 1000 for r in g]
            print(
                m,
                round(statistics.median(t[m]), 5),
                statistics.median(int(r["peak_kib"]) for r in g),
            )
        for ref in modes(op):
            if ref == "auto":
                continue
            ratios = [a / b for a, b in zip(t["auto"], t[ref])]
            print(
                ref,
                "paired %",
                *[round((x - 1) * 100, 1) for x in statistics.quantiles(ratios, n=4)],
                "wins",
                sum(x < 1 for x in ratios),
            )
    assert total == len(rows)


if __name__ == "__main__":
    if sys.argv[1:] == ["--run"]:
        with tempfile.TemporaryDirectory() as tmp:
            run(Path(tmp))
    report()
