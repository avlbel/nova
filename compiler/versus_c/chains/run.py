"""Measure checked pipeline fusion on Linux with identical i32 inputs."""

import csv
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

ROUNDS = 17
SOURCE = (HERE / "work.nova").read_text()


def build(d):
    apps = {}

    def call(*args):
        sp.run(args, check=True, cwd=HERE)

    def app(name, *args):
        apps[name] = d / name
        call("cc", "-O3", "-march=native", "-I", d, "driver.c", *args, "-o", apps[name])

    for name in ("staged", "portable", "auto"):
        c = Compiler(
            SOURCE,
            opt_ranges=True,
            loop_ir="portable" if name == "portable" else "auto",
            fuse_loops=name != "staged",
        )
        (d / "generated.h").write_text(c.build(True))
        assert {k for k, v in c.info.items() if "fusion" in v} == (
            set(OPS) if name != "staged" else set()
        )
        app(name, "bridge.c")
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


def verify(apps):
    rng = random.Random(427)
    for n in [0, 1, 7, 8, 15, 16, 17, 31, 32, 63, 64, 127]:
        xs = [
            rng.choice([-310, -8, -7, 0, 10, 192, 193, 199, 200, 210]) for _ in range(n)
        ]
        data = struct.pack(f"<{n}i", *xs)
        for op, case in enumerate(OPS):
            expected = reference(op, xs)
            for name, app in apps.items():
                res = sp.check_output([app, str(n), "1", str(op)], input=data)
                if int(res.split()[-1]) != expected:
                    raise ValueError((case, name, xs, res, expected))


OPS = (
    "short",
    "classic",
    "compact",
    "split",
    "window",
    "tally",
    "highest",
    "lowest",
    "search",
    "signed_sum",
)


def reference(op, xs):
    if op <= 3:
        return sum(x + (0, 7, 21, 21)[op] for x in xs if x >= 0)
    shifted = [x + 7 for x in xs]
    if op == 4:
        return sum(y + 7 for y in shifted if 0 <= y < 200)
    if op == 5:
        return sum(0 <= y < 200 for y in shifted)
    if op == 6:
        return max((y for y in shifted if 7 <= y < 200), default=0)
    if op == 7:
        return min(0, min((x + 7 for x in xs if x < 200), default=0))
    if op == 8:
        kept = [y for y in shifted if y >= 0]
        return kept.index(17) if 17 in kept else len(kept)
    return sum(x + 7 for x in xs if x < 200)


def measure(apps, path):
    verify(apps)
    rng = random.Random(4792)
    xs = [rng.randrange(-512, 512) for _ in range(2**20 + 3)]
    cases = []
    for suffix, data, reps, ops in [
        ("", xs, 4, range(len(OPS))),
        ("_tiny", xs[:13], 100000, [2, 3]),
        ("_none", [-1] * len(xs), 4, [3]),
        ("_all", [abs(x) for x in xs], 4, [3]),
    ]:
        blob = struct.pack(f"<{len(data)}i", *data)
        for op in ops:
            cases.append((OPS[op] + suffix, op, blob, reps, reference(op, data)))
    names = list(apps)
    with path.open("w", newline="") as out:
        w = csv.writer(out, lineterminator="\n")
        w.writerow(
            ["case", "n", "mode", "round", "reps", "ns", "hwm_kib", "vm_kib", "result"]
        )
        for r in range(ROUNDS):
            rng.shuffle(cases)
            for case, op, data, reps, expected in cases:
                rng.shuffle(names)
                n = len(data) // 4
                for name in names:
                    result = sp.check_output(
                        [apps[name], str(n), str(reps), str(op)], input=data
                    )
                    elapsed, rss, vm, value = map(int, result.split())
                    if value != expected:
                        raise ValueError((case, name, value, expected))
                    w.writerow([case, n, name, r, reps, elapsed, rss, vm, value])
            out.flush()
            print(r + 1, flush=True)


def report(path):
    groups = {}
    with path.open() as f:
        for row in csv.DictReader(f):
            groups.setdefault(row["case"], {}).setdefault(row["mode"], []).append(
                (
                    int(row["ns"]) / int(row["reps"]) / 1000,
                    int(row["hwm_kib"]),
                    int(row["vm_kib"]),
                )
            )
    for case, rows in groups.items():
        print(case)
        for name in sorted(rows):
            print(name, *[round(statistics.median(col), 5) for col in zip(*rows[name])])


if __name__ == "__main__":
    path = HERE / "results.csv"
    if sys.argv[1:] == ["--run"]:
        with tempfile.TemporaryDirectory() as tmp:
            measure(build(Path(tmp)), path)
    report(path)
