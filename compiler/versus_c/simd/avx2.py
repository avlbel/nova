"""Rebuild Nova and Goose for x86-64-v3 on the same host, including SIMD tails."""

import csv
import random
import statistics
import struct
import subprocess as sp
import sys
import tempfile
from pathlib import Path

from run import CASES, HERE, Compiler, expected, nova

MODES = ("reserve", "simd", "goose")
PATH = HERE / "avx2.csv"


def build(d, case, mode):
    path = d / f"{case}_{mode}"
    args = []
    if mode == "goose":
        from kernels import goose

        (d / "kernel.goose").write_text(goose(case))
        sp.run(
            [
                "goose",
                "--standalone",
                "--header",
                d / "go.h",
                "-o",
                d / "go.c",
                d / "kernel.goose",
            ],
            check=True,
        )
        args = ["-DGOOSE", d / "go.c", "-lm", "-ldl", "-pthread"]
    else:
        c = Compiler(
            nova(case),
            opt_ranges=True,
            static_lanes=True,
            array_layout="reserve",
            array_math=mode == "simd",
        )
        (d / "generated.h").write_text(c.build())
    sp.run(
        [
            "cc",
            "-O3",
            "-march=x86-64-v3",
            "-I",
            d,
            "../chains/driver.c",
            "../lanes/bridge.c",
            *args,
            "-o",
            path,
        ],
        cwd=HERE,
        check=True,
    )
    asm = sp.check_output(["objdump", "-d", path], text=True)
    assert "%zmm" not in asm
    if mode == "simd":
        assert any("vpaddd" in line and "%ymm" in line for line in asm.splitlines())
    return path


def measure(d):
    tests = ("one", "six", "twenty")
    apps = {(case, mode): build(d, case, mode) for case in tests for mode in MODES}
    rng = random.Random(5282)
    xs = [rng.randrange(-1024, 1024) for _ in range(4096)]
    jobs = [
        (case, n) for case in tests for n in (13, 31, 127, 128, 129, 255, 1024, 4096)
    ]
    modes = list(MODES)
    with PATH.open("w", newline="") as out:
        w = csv.writer(out, lineterminator="\n")
        w.writerow(["case", "n", "mode", "round", "reps", "ns", "result"])
        for r in range(21):
            rng.shuffle(jobs)
            for case, n in jobs:
                data = struct.pack(f"<{n}i", *xs[:n])
                value = expected(case, xs[:n])
                reps = max(100, 3_000_000 // (CASES[case] * n))
                rng.shuffle(modes)
                for mode in modes:
                    ns, _, _, result = map(
                        int,
                        sp.check_output(
                            [apps[case, mode], str(n), str(reps), "0"], input=data
                        ).split(),
                    )
                    if result != value:
                        raise ValueError((mode, case, n, result, value))
                    w.writerow([case, n, mode, r, reps, ns, result])
            out.flush()


if __name__ == "__main__":
    if "--run" in sys.argv:
        with tempfile.TemporaryDirectory() as tmp:
            measure(Path(tmp))
    groups = {}
    with PATH.open() as f:
        for row in csv.DictReader(f):
            groups.setdefault((row["case"], int(row["n"])), {}).setdefault(
                row["mode"], []
            ).append(int(row["ns"]) / int(row["reps"]))
    print("ns/call", *MODES, "simd beats goose")
    for k, data in sorted(groups.items()):
        print(
            *k,
            *[round(statistics.median(data[m]), 2) for m in MODES],
            sum(x < y for x, y in zip(data["simd"], data["goose"])),
        )
