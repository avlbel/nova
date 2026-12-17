"""Measure replay with interleaved narrow and wide cancelling inputs."""

import csv
import random
import statistics
import struct
import subprocess as sp
import sys
import tempfile
from pathlib import Path

from run import CASES, HERE, MATH, STRAIGHT, Compiler, expected, nova

PATH = HERE / "mixed.csv"


def build_app(d, case, mode):
    c = Compiler(
        nova(case),
        opt_ranges=True,
        static_lanes=True,
        array_layout="reserve",
        array_math=MATH[mode],
    )
    (d / "generated.h").write_text(c.build())
    path = d / (case + "_" + mode)
    value = expected(case, [0] * 128)
    sp.run(
        [
            "cc",
            "-O3",
            "-march=native",
            "-I",
            d,
            f"-DEXPECTED={value}",
            "../chains/driver.c",
            "mixed.c",
            "-o",
            path,
        ],
        check=True,
        cwd=HERE,
    )
    return path


def measure(d):
    apps = {(case, m): build_app(d, case, m) for case in STRAIGHT for m in MATH}
    rng = random.Random(5331)
    jobs = [(case, pct) for case in STRAIGHT for pct in (0, 1, 10, 50, 90, 100)]
    with PATH.open("w", newline="") as out:
        w = csv.writer(out, lineterminator="\n")
        w.writerow(["case", "wide_percent", "mode", "round", "calls", "ns", "result"])
        for r in range(21):
            rng.shuffle(jobs)
            for case, pct in jobs:
                wide = [True] * pct + [False] * (100 - pct)
                rng.shuffle(wide)
                xs = []
                for high in wide:
                    for _ in range(64):
                        x = (
                            rng.randint(45_000_000, 50_000_000)
                            if high
                            else rng.randint(-128, 127)
                        )
                        xs.extend([x, -x])
                reps = max(25, 1_000_000 // (12800 * CASES[case]))
                data = struct.pack("=12800i", *xs)
                modes = list(MATH)
                rng.shuffle(modes)
                for mode in modes:
                    ns, _, _, result = map(
                        int,
                        sp.check_output(
                            [apps[case, mode], "12800", str(reps), "0"], input=data
                        ).split(),
                    )
                    if result != expected(case, xs):
                        raise ValueError((case, pct, mode, result))
                    w.writerow([case, pct, mode, r, 100 * reps, ns, result])
            out.flush()


if __name__ == "__main__":
    if "--run" in sys.argv:
        with tempfile.TemporaryDirectory() as tmp:
            measure(Path(tmp))
    groups = {}
    with PATH.open() as f:
        for row in csv.DictReader(f):
            groups.setdefault((row["case"], int(row["wide_percent"])), {}).setdefault(
                row["mode"], []
            ).append(int(row["ns"]) / int(row["calls"]))
    print("case wide% ns/call", *MATH, "fold beats scan")
    for k, data in sorted(groups.items()):
        print(
            *k,
            *[round(statistics.median(data[m]), 2) for m in MATH],
            sum(x < y for x, y in zip(data["fold"], data["scan"])),
        )
