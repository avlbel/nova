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

    loops = (HERE.parent / "loops" / "work.nova").read_text()
    controls = (
        loops[loops.index("fn keep(") : loops.index("fn peak(")]
        .replace("fn keep(", "fn pack_into(")
        .replace("fn shift(", "fn add_into(")
    )
    for name in ("staged", "ir3", "portable", "fused"):
        fuse = name in ("fused", "portable")
        source = SOURCE + controls if name == "ir3" else SOURCE
        c = Compiler(
            source,
            opt_ranges=True,
            loop_ir="portable" if name == "portable" else "auto",
            fuse_loops=fuse,
        )
        (d / "generated.h").write_text(c.build(True))
        assert ("fusion" in c.info["pipeline"]) == fuse
        if name == "ir3":
            assert all("loop_ir" in c.info[k] for k in ("pack_into", "add_into"))
            app(name, "-DIR3", "bridge.c")
            app("wide3", "-DIR3", "-DWIDE", "bridge.c")
        else:
            app(name, "bridge.c")
    app("c", "work.c")
    app("c_mask", "-DMASKED", "work.c")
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
    for name, flags in [("rust", []), ("rust_mask", ["--cfg", "masked"])]:
        call(
            "rustc",
            *flags,
            "--edition=2021",
            "-Copt-level=3",
            "-Ctarget-cpu=native",
            "--crate-type=staticlib",
            "work.rs",
            "-o",
            d / "rust.a",
        )
        app(name, d / "rust.a", "-lm", "-ldl", "-pthread")
    call(
        "goose", "--standalone", "--header", d / "go.h", "-o", d / "go.c", "work.goose"
    )
    app("goose", "-DGOOSE", "bridge.c", d / "go.c", "-lm", "-ldl", "-pthread")
    app(
        "goose_mask",
        "-DGOOSE",
        "-DMASKED",
        "bridge.c",
        d / "go.c",
        "-lm",
        "-ldl",
        "-pthread",
    )
    return apps


def pack(xs):
    return struct.pack(f"<{len(xs)}i", *xs)


def cases():
    rng = random.Random(27451)
    n = 2**20 + 3
    xs = [rng.randrange(512) for _ in range(n)]
    tickets = [rng.randrange(100) for _ in range(n)]
    for pct in (0, 1, 50, 99, 100):
        yield f"random{pct}", [x if t < pct else -x - 1 for x, t in zip(xs, tickets)], 5
    for span in (1, 256):
        yield (
            f"blocks{span}",
            [x if i // span % 2 else -x - 1 for i, x in enumerate(xs)],
            5,
        )
    yield "full", xs[: 2**20] * 2, 3
    yield "tiny", [x if i % 2 else -x - 1 for i, x in enumerate(xs[:13])], 100000


def measure(apps, path, rounds):
    rng = random.Random(491)
    names = list(apps)
    with path.open("w", newline="") as out:
        w = csv.writer(out, lineterminator="\n")
        w.writerow(
            [
                "case",
                "n",
                "selected",
                "mode",
                "round",
                "reps",
                "ns",
                "hwm_kib",
                "vm_kib",
                "result",
            ]
        )
        for case, xs, reps in cases():
            data = pack(xs)
            count = sum(x >= 0 for x in xs)
            expected = sum(x + 7 for x in xs if x >= 0)
            assert expected <= 2**31 - 1
            for r in range(rounds):
                rng.shuffle(names)
                for name in names:
                    result = sp.check_output(
                        [apps[name], str(len(xs)), str(reps)], input=data
                    )
                    elapsed, rss, vm, value = map(int, result.split())
                    if value != expected:
                        raise ValueError((case, name, value, expected))
                    w.writerow(
                        [case, len(xs), count, name, r, reps, elapsed, rss, vm, value]
                    )
            out.flush()
            print(case, flush=True)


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
            measure(build(Path(tmp)), path, ROUNDS)
    report(path)
