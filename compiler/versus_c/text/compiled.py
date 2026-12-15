"""Measure checked Nova code and controls on identical parsed input."""

import csv
import os
import random
import subprocess as sp
import tempfile
from collections import defaultdict
from pathlib import Path
from statistics import median

import experiment as bench

from nova01 import Compiler

modes = ["nova", "opt", "offsets", "c", "reuse", "cpp", "rust", "goose"]


def compile_nova(d, mode="nova", sanitize=False):
    code = Compiler(Path("compiled.nova").read_text(), opt_ranges=mode == "opt").build(
        library=True
    )
    (d / "generated.h").write_text(code)
    flags = (
        ["-O2", "-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-no-pie"]
        if sanitize
        else bench.FLAGS
    )
    sp.run(
        ["cc", *flags, "-I", d, "driver.c", "compiled.c", "-o", d / mode], check=True
    )
    return d / mode


def benchmark(d):
    apps = bench.build(d)
    for mode in ("nova", "opt"):
        apps[mode] = compile_nova(d, mode)
    bench.check(apps)
    rng = random.Random(2741)
    with open("compiled.csv", "w") as f:
        out = csv.writer(f, lineterminator="\n")
        out.writerow(
            [
                "kind",
                "plan",
                "round",
                "mode",
                "reps",
                "hash",
                "storage",
                "build_ns",
                "read_ns",
                "total_ns",
                "peak_kib",
            ]
        )
        for kind, _, rows in bench.documents():
            for plan in bench.PLANS:
                reps = 4 if kind == "text" else 10
                for r in range(21):
                    case = bench.prepare(rows, plan, 9123 + r)
                    for m in rng.sample(modes, len(modes)):
                        out.writerow(
                            [kind, plan, r, m, reps, *bench.run(apps[m], case, reps)]
                        )
                f.flush()
                print(kind, plan, "passed", flush=True)


def verify(d):
    os.environ["ASAN_OPTIONS"] = "detect_leaks=0"
    apps = {mode: compile_nova(d, mode, sanitize=True) for mode in ("nova", "opt")}
    bench.check(apps)
    for kind, _, rows in bench.documents():
        for plan in bench.PLANS:
            case = bench.prepare(rows, plan, 9123)
            for app in apps.values():
                bench.run(app, case, 2)
        print(kind, "checked both Nova builds")


def report():
    groups = defaultdict(dict)
    with open("compiled.csv") as f:
        for record in csv.DictReader(f):
            runs = groups[record["kind"], record["plan"], record["mode"]]
            r = int(record["round"])
            assert r not in runs
            runs[r] = record
    assert len(groups) == len(modes) * 9
    print("mode build_us read_us total_us peak_KiB")
    for kind, _, rows in bench.documents():
        size = sum(len(s.encode()) for s in rows) + 4 * (len(rows) + 1)
        for plan in bench.PLANS:
            print(kind, plan)
            expected = [bench.prepare(rows, plan, 9123 + r)[2] for r in range(21)]
            for m in modes:
                runs = groups[kind, plan, m]
                assert len(runs) == 21
                for r, h in enumerate(expected):
                    assert int(runs[r]["hash"]) == h
                    if m in ("nova", "opt", "reuse", "offsets"):
                        assert int(runs[r]["storage"]) == size
                print(
                    m,
                    *[
                        round(
                            median(
                                int(v[k]) / int(v["reps"]) / 1000 for v in runs.values()
                            ),
                            2,
                        )
                        for k in ("build_ns", "read_ns", "total_ns")
                    ],
                    median(int(v["peak_kib"]) for v in runs.values()),
                )


if __name__ == "__main__":
    import sys

    with tempfile.TemporaryDirectory() as tmp:
        if sys.argv[1:] == ["--verify"]:
            verify(Path(tmp))
        else:
            if sys.argv[1:] == ["--run"]:
                benchmark(Path(tmp))
            report()
