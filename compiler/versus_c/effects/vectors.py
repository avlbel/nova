"""Diagnostic control: full report with automatic vectorization enabled/disabled."""

import csv
import random
import statistics
import subprocess as sp
import sys
import tempfile
from pathlib import Path

from run import HERE, Compiler, dataset, optimize

MODES = ("base", "guards", "base_scalar", "guards_scalar")


def measure(d, flags):
    dataset(d, flags)
    source = ((HERE / "flags" if flags else HERE) / "work.nova").read_text()
    for mode in MODES:
        c = (
            optimize(source, budget=0, prove_arithmetic=True)[0]
            if mode.startswith("guards")
            else Compiler(source)
        )
        (d / "generated.h").write_text(c.build(library=True))
        options = ["-fno-tree-vectorize"] if mode.endswith("_scalar") else []
        sp.run(
            [
                "cc",
                "-O3",
                "-march=native",
                *options,
                "-I",
                d,
                "driver.c",
                "bridge.c",
                "-o",
                d / mode,
            ],
            check=True,
            cwd=HERE,
        )
        asm = sp.check_output(
            ["objdump", "-d", "--disassemble=fn_both", d / mode], text=True
        )
        print(mode, "zmm" in asm)
    rng = random.Random(5704)
    modes = list(MODES)
    with (d / "vectors.csv").open("w", newline="") as out:
        w = csv.writer(out, lineterminator="\n")
        w.writerow(["round", "mode", "reps", "ns", "hwm_kib"])
        for i in range(15):
            rng.shuffle(modes)
            for mode in modes:
                stats = sp.check_output([d / mode, d / "data", "1"], text=True).split()
                w.writerow([i, mode, *stats])


if __name__ == "__main__":
    for flags in (False, True):
        dest = (HERE / "flags" if flags else HERE) / "vectors.csv"
        if "--run" in sys.argv:
            with tempfile.TemporaryDirectory() as tmp:
                d = Path(tmp)
                measure(d, flags)
                dest.write_bytes((d / "vectors.csv").read_bytes())
        with dest.open() as f:
            rows = list(csv.DictReader(f))
        for mode in MODES:
            times = [
                int(x["ns"]) / int(x["reps"]) / 1e6 for x in rows if x["mode"] == mode
            ]
            print(dest.parent.name, mode, round(statistics.median(times), 4))
