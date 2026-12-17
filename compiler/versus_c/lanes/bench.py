"""Time the same simultaneous array lifetimes in different implementations."""

import csv
import random
import statistics
import struct
import subprocess as sp
import sys
import tempfile
from pathlib import Path

from kernels import CASES, goose, nova

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from nova01 import Compiler

MODES = ("dynamic", "planned", "c", "cpp", "rust", "goose")


def expected(case, xs):
    k = CASES[case]
    base = k * sum(xs)
    delta = len(xs) * k * (k + 1) // 2
    if case == "branches":
        return base * 8
    return (base + delta) * (8 if case == "nested" else 1)


def build(d, case):
    apps = {}

    def call(*args):
        sp.run(args, cwd=HERE, check=True)

    flags = ["-O3", "-march=native", "-I", d]

    def app(mode, *args):
        path = d / (case + "_" + mode)
        call("cc", *flags, "../chains/driver.c", *args, "-o", path)
        apps[mode] = path

    source = nova(case)
    for mode in ("dynamic", "planned"):
        c = Compiler(source, opt_ranges=True, static_lanes=mode == "planned")
        code = c.build()
        if mode == "planned":
            print(case, c.info["main"]["static_lanes"], flush=True)
        (d / "generated.h").write_text(code)
        app(mode, "bridge.c")
        call("cc", *flags, "-x", "c", d / "generated.h", "-o", d / "example")
        assert (
            sp.run([d / "example"], check=False).returncode == expected(case, [5]) % 256
        )
    k = CASES[case]
    rounds = 8 if case in ("nested", "branches") else 1
    defines = [f"-DK={k}", f"-DROUNDS={rounds}", "-D" + case.upper()]
    app("c", *defines, "work.c")
    call(
        "g++",
        "-x",
        "c++",
        "-std=c++17",
        *flags,
        *defines,
        "-c",
        "work.c",
        "-o",
        d / "cxx.o",
    )
    app("cpp", d / "cxx.o", "-lstdc++")
    rs = (
        (HERE / "work.rs")
        .read_text()
        .replace("WIDTH", str(k))
        .replace("TIMES", str(rounds))
    )
    (d / "kernel.rs").write_text(rs)
    call(
        "rustc",
        "--edition=2021",
        "-Copt-level=3",
        "-Ctarget-cpu=native",
        "--cfg",
        case,
        "--crate-type=staticlib",
        d / "kernel.rs",
        "-o",
        d / "rust.a",
    )
    app("rust", d / "rust.a", "-lm", "-ldl", "-pthread")
    (d / "kernel.goose").write_text(goose(case))
    call(
        "goose",
        "--standalone",
        "--header",
        d / "go.h",
        "-o",
        d / "go.c",
        d / "kernel.goose",
    )
    app("goose", "-DGOOSE", "bridge.c", d / "go.c", "-lm", "-ldl", "-pthread")
    return apps


def measure(d, path):
    apps = {case: build(d, case) for case in CASES}
    rng = random.Random(4379)
    xs = [rng.randrange(-128, 128) for _ in range(128)]
    cases = []
    for case in CASES:
        for n in (1, 13, 128):
            mult = 8 if case in ("branches", "nested") else 1
            reps = max(500, min(200000, 1_000_000 // (CASES[case] * n * mult)))
            cases.append(
                (case, n, reps, struct.pack(f"<{n}i", *xs[:n]), expected(case, xs[:n]))
            )
    modes = list(MODES)
    with path.open("w", newline="") as out:
        w = csv.writer(out, lineterminator="\n")
        w.writerow(
            ["case", "n", "mode", "round", "reps", "ns", "hwm_kib", "vm_kib", "result"]
        )
        for r in range(21):
            rng.shuffle(cases)
            for case, n, reps, data, value in cases:
                rng.shuffle(modes)
                for mode in modes:
                    ns, rss, vm, result = map(
                        int,
                        sp.check_output(
                            [apps[case][mode], str(n), str(reps), "0"], input=data
                        ).split(),
                    )
                    if result != value:
                        raise ValueError((mode, case, n, result, value))
                    w.writerow([case, n, mode, r, reps, ns, rss, vm, result])
            out.flush()
            print(r + 1, flush=True)


def report(path):
    groups = {}
    with path.open() as f:
        for row in csv.DictReader(f):
            groups.setdefault((row["case"], int(row["n"])), {}).setdefault(
                row["mode"], []
            ).append(int(row["ns"]) / int(row["reps"]))
    print("ns/call", *MODES, "wins")
    for k, data in sorted(groups.items()):
        print(
            *k,
            *[round(statistics.median(data[m]), 2) for m in MODES],
            sum(x < y for x, y in zip(data["planned"], data["dynamic"])),
        )


if __name__ == "__main__":
    path = HERE / "results.csv"
    if "--run" in sys.argv:
        with tempfile.TemporaryDirectory() as tmp:
            measure(Path(tmp), path)
    report(path)
