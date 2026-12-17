"""Measure compact private storage against checked, offset and hoisted controls."""

import csv
import random
import statistics
import struct
import subprocess as sp
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lanes"))
from bench import CASES, Compiler, build, expected, nova

MODES = (
    "planned",
    "offset",
    "hoist",
    "auto",
    "bounded_hoist",
    "bounded_auto",
    "c",
    "cpp",
    "rust",
    "goose",
)
LARGE = ("planned", "offset", "hoist", "auto", "goose")


FOLLOWUP = ("offset", "hoist", "auto", "reserve")


def variants(d, case, followup):
    apps = {} if followup else build(d, case)
    for mode in FOLLOWUP if followup else MODES[1:6]:
        source = nova(case)
        bounded = mode.startswith("bounded_")
        if bounded:
            source = source.replace(
                "-> i32 {\n",
                "-> i32 {\nif xs.len > 128 { return 0 }\n",
                2 if case == "nested" else 1,
            )
        c = Compiler(
            source,
            opt_ranges=True,
            static_lanes=True,
            array_layout=mode.removeprefix("bounded_"),
        )
        (d / "generated.h").write_text(c.build())
        plans = [x["array_layout"] for x in c.info.values() if "array_layout" in x]
        assert len(plans) == int(mode != "offset" and case != "shared")
        if plans:
            assert plans[0]["fixed"] == bounded
            assert plans[0]["roots"] == CASES[case] * (2 if case == "branches" else 1)
        apps[mode] = d / (case + "_" + mode)
        sp.run(
            [
                "cc",
                "-O3",
                "-march=native",
                "-I",
                d,
                "../chains/driver.c",
                "../lanes/bridge.c",
                "-o",
                apps[mode],
            ],
            cwd=HERE,
            check=True,
        )
    return apps


def measure(d, path, followup):
    tests = ("one", "six", "twenty") if followup else CASES
    apps = {case: variants(d, case, followup) for case in tests}
    rng = random.Random(9217 if followup else 4379)
    xs = [rng.randrange(-128, 128) for _ in range(1024)]
    cases = []
    for case in tests:
        k = CASES[case]
        for n in (1, 13, 128, 129, 1024):
            if followup and n == 1:
                continue
            mult = 8 if case in ("branches", "nested") else 1
            reps = max(50, min(200000, 1_000_000 // (k * n * mult)))
            if followup:
                reps = 4_000_000 // (k * n)
            cases.append(
                (case, n, reps, struct.pack(f"<{n}i", *xs[:n]), expected(case, xs[:n]))
            )
    with path.open("w", newline="") as out:
        w = csv.writer(out, lineterminator="\n")
        w.writerow(
            ["case", "n", "mode", "round", "reps", "ns", "hwm_kib", "vm_kib", "result"]
        )
        modes = list(FOLLOWUP)
        for r in range(21):
            rng.shuffle(cases)
            for case, n, reps, data, value in cases:
                if not followup:
                    modes = list(MODES if n <= 128 else LARGE)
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


def report(path, followup):
    groups = {}
    with path.open() as f:
        for row in csv.DictReader(f):
            groups.setdefault((row["case"], int(row["n"])), {}).setdefault(
                row["mode"], []
            ).append(int(row["ns"]) / int(row["reps"]))
    a, b = ("reserve", "offset") if followup else ("auto", "hoist")
    modes = FOLLOWUP if followup else MODES
    print("ns/call", *modes, a, "beats", b)
    for k, data in sorted(groups.items()):
        print(
            *k,
            *[
                round(statistics.median(data[m]), 2) if m in data else "-"
                for m in modes
            ],
            sum(x < y for x, y in zip(data[a], data[b])),
        )


if __name__ == "__main__":
    followup = "--followup" in sys.argv
    path = HERE / ("followup.csv" if followup else "results.csv")
    if "--run" in sys.argv:
        with tempfile.TemporaryDirectory() as tmp:
            measure(Path(tmp), path, followup)
    report(path, followup)
