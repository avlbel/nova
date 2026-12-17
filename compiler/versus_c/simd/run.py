"""Compare array math guards, alias information and compiler vectorization."""

import csv
import random
import re
import statistics
import struct
import subprocess as sp
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE.parent / "lanes"))
from bench import CASES, Compiler, build, expected, nova

NOVA = ("reserve", "recheck", "scalar", "plain", "simd")
MODES = (*NOVA, "c", "cpp", "rust", "goose")


def recheck(a, b):
    # Diagnostic build only. The guard already proves these checks redundant.
    return f'narrow((int64_t)({a}) + ({b}),"control")'


def compile_nova(d, case, mode, log):
    import arraymath01

    c = Compiler(
        nova(case),
        opt_ranges=True,
        static_lanes=True,
        array_layout="reserve",
        array_math=mode != "reserve",
    )
    with (
        patch.object(
            arraymath01, "add", recheck if mode == "recheck" else arraymath01.add
        ),
        patch.object(
            arraymath01,
            "INDEPENDENT",
            "" if mode == "plain" else arraymath01.INDEPENDENT,
        ),
    ):
        code = c.build()
    widths = [w for info in c.info.values() for w in info.get("array_math", [])]
    if mode == "reserve" or case == "shared":
        assert not widths
    else:
        assert widths == [CASES[case]] * (2 if case == "branches" else 1)
    (d / "generated.h").write_text(code)
    app = d / (case + "_" + mode)
    flags = ["-fno-tree-vectorize"] if mode == "scalar" else []
    result = sp.run(
        [
            "cc",
            "-O3",
            "-march=native",
            "-fopt-info-vec-optimized",
            *flags,
            "-I",
            d,
            "../chains/driver.c",
            "../lanes/bridge.c",
            "-o",
            app,
        ],
        cwd=HERE,
        check=True,
        capture_output=True,
        text=True,
    )
    vectorized = {}
    for line, width in re.findall(
        r"generated.h:(\d+):\d+: optimized: loop vectorized using (\d+) byte",
        result.stderr,
    ):
        vectorized.setdefault(int(line), set()).add(int(width))
    asm = sp.check_output(["objdump", "-d", app], text=True)
    log.writerow(
        [
            case,
            mode,
            len(re.findall(r"\bvpaddd\b", asm)),
            " ".join(
                str(max(vectorized.get(i, {0})))
                for i, line in enumerate(code.splitlines(), 1)
                if "for (size_t j=" in line
            ),
        ]
    )
    return app


def measure(d):
    apps = {}
    with (HERE / "vectors.csv").open("w", newline="") as out:
        log = csv.writer(out, lineterminator="\n")
        log.writerow(["case", "mode", "vpaddd", "scan_fill_reverse_bytes_per_group"])
        for case in CASES:
            apps[case] = build(d, case)
            for mode in NOVA:
                apps[case][mode] = compile_nova(d, case, mode, log)
    rng = random.Random(4379)
    xs = [rng.randrange(-128, 128) for _ in range(1024)]
    tests = []
    for case in CASES:
        for n in (1, 13, 128, 129, 1024):
            tests.append((case, "small", xs[:n]))
        if case in ("one", "six", "twenty"):
            tests.append((case, "wide", [50_000_000, -50_000_000] * 64))
    with (HERE / "results.csv").open("w", newline="") as out:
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
            rng.shuffle(tests)
            for case, kind, values in tests:
                n = len(values)
                modes = list(MODES if n <= 128 else (*NOVA, "goose"))
                rng.shuffle(modes)
                reps = max(
                    100,
                    min(
                        300000,
                        2_000_000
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


def report():
    groups = {}
    with (HERE / "results.csv").open() as f:
        for row in csv.DictReader(f):
            groups.setdefault(
                (row["case"], row["input"], int(row["n"])), {}
            ).setdefault(row["mode"], []).append(int(row["ns"]) / int(row["reps"]))
    print("ns/call", *MODES, "simd beats goose")
    for k, data in sorted(groups.items()):
        print(
            *k,
            *[
                round(statistics.median(data[m]), 2) if m in data else "-"
                for m in MODES
            ],
            sum(x < y for x, y in zip(data["simd"], data["goose"])),
        )


if __name__ == "__main__":
    if "--run" in sys.argv:
        with tempfile.TemporaryDirectory() as tmp:
            measure(Path(tmp))
    report()
