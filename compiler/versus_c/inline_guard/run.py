"""Measure checked pre-scan, speculative fill and dead-output reduction."""

import csv
import random
import re
import statistics
import struct
import subprocess as sp
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lanes"))
from bench import CASES, Compiler, build, expected, goose, nova

STRAIGHT = ("one", "six", "twenty")
MATH = {"scan": True, "inline": "inline", "fold": "fold"}
REFERENCES = ("c", "cpp", "rust", "goose", "formula")


def variants(d, case, avx2, log):
    apps = {} if avx2 else build(d, case)
    arch = "x86-64-v3" if avx2 else "native"

    def app(mode, *args):
        path = d / (case + "_" + mode)
        apps[mode] = path
        result = sp.run(
            [
                "cc",
                "-O3",
                "-march=" + arch,
                "-fopt-info-vec-optimized",
                "-I",
                d,
                "../chains/driver.c",
                *args,
                "-o",
                path,
            ],
            check=True,
            cwd=HERE,
            text=True,
            capture_output=True,
        )
        return result.stderr

    if avx2:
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
        app(
            "goose",
            "-DGOOSE",
            "../lanes/bridge.c",
            d / "go.c",
            "-lm",
            "-ldl",
            "-pthread",
        )
    if case in STRAIGHT:
        app("formula", f"-DK={CASES[case]}", "formula.c")
    for mode, option in MATH.items():
        c = Compiler(
            nova(case),
            opt_ranges=True,
            static_lanes=True,
            array_layout="reserve",
            array_math=option,
        )
        code = c.build()
        groups = [w for info in c.info.values() for w in info.get("array_math", [])]
        assert groups == [CASES[case]] * {"shared": 0, "branches": 2}.get(case, 1)
        (d / "generated.h").write_text(code)
        diag = app(mode, "../lanes/bridge.c")
        vec = {}
        for num, width in re.findall(
            r"generated.h:(\d+):\d+: optimized: loop vectorized using (\d+) byte", diag
        ):
            vec[int(num)] = max(int(width), vec.get(int(num), 0))
        widths = [
            vec.get(i, 0)
            for i, row in enumerate(code.splitlines(), 1)
            if "for (size_t j=" in row
        ]
        assert len(widths) == len(groups) * {"scan": 3, "inline": 2, "fold": 1}[mode]
        log.writerow([case, mode, " ".join(map(str, widths))])
    return apps


def measure(d, avx2):
    cases = STRAIGHT if avx2 else CASES
    prefix = "avx2" if avx2 else "native"
    with (HERE / (prefix + "_loops.csv")).open("w", newline="") as out:
        log = csv.writer(out, lineterminator="\n")
        log.writerow(["case", "mode", "bytes_per_loop"])
        apps = {case: variants(d, case, avx2, log) for case in cases}
    rng = random.Random(4379 if not avx2 else 5302)
    xs = [rng.randrange(-128, 128) for _ in range(65536)]
    jobs = []
    for case in cases:
        for n in (1, 13, 127, 128, 129, 1024):
            jobs.append((case, "small", xs[:n]))
        if case in STRAIGHT:
            jobs.extend(
                [(case, "small", xs), (case, "wide", [50_000_000, -50_000_000] * 64)]
            )
    with (HERE / (prefix + ".csv")).open("w", newline="") as out:
        w = csv.writer(out, lineterminator="\n")
        w.writerow(
            [
                "case",
                "input",
                "n",
                "mode",
                "round",
                "reps",
                "ns",
                "hwm_kib",
                "vm_kib",
                "result",
            ]
        )
        for r in range(21):
            rng.shuffle(jobs)
            for case, kind, values in jobs:
                n = len(values)
                modes = [
                    *MATH,
                    *(
                        m
                        for m in REFERENCES
                        if m in apps[case] and (n <= 128 or m in ("goose", "formula"))
                    ),
                ]
                rng.shuffle(modes)
                reps = max(
                    8,
                    min(
                        300000,
                        3_000_000
                        // (
                            CASES[case]
                            * n
                            * (8 if case in ("branches", "nested") else 1)
                        ),
                    ),
                )
                data = struct.pack(f"<{n}i", *values)
                value = expected(case, values)
                for mode in modes:
                    ns, rss, vm, result = map(
                        int,
                        sp.check_output(
                            [apps[case][mode], str(n), str(reps), "0"], input=data
                        ).split(),
                    )
                    if result != value:
                        raise ValueError((mode, case, n, result, value))
                    w.writerow([case, kind, n, mode, r, reps, ns, rss, vm, result])
            out.flush()
            print(r + 1, flush=True)


def report(avx2):
    groups = {}
    with (HERE / ("avx2.csv" if avx2 else "native.csv")).open() as f:
        for row in csv.DictReader(f):
            groups.setdefault(
                (row["case"], row["input"], int(row["n"])), {}
            ).setdefault(row["mode"], []).append(int(row["ns"]) / int(row["reps"]))
    print("ns/call", *MATH, *REFERENCES, "wins vs scan (inline, fold)")
    for k, data in sorted(groups.items()):
        print(
            *k,
            *[
                round(statistics.median(data[m]), 2) if m in data else "-"
                for m in (*MATH, *REFERENCES)
            ],
            *(
                sum(x < y for x, y in zip(data[m], data["scan"]))
                for m in ("inline", "fold")
            ),
        )


if __name__ == "__main__":
    avx2 = "--avx2" in sys.argv
    if "--run" in sys.argv:
        with tempfile.TemporaryDirectory() as tmp:
            measure(Path(tmp), avx2)
    report(avx2)
