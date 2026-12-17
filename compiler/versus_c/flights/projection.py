"""Full Nova CSV query vs manually projecting three columns, same binary."""

import csv
import random
import statistics
import struct
import subprocess as sp
import sys
import tempfile
from pathlib import Path

from run import HERE, Compiler, documents

PATH = HERE / "projection.csv"
MODES = ("all", "three")


def measure(d, source):
    documents(d, source)
    code = (HERE.parents[1] / "examples/v01/csv.nova").read_text().split("fn main(")[0]
    code += "".join(
        (HERE / name).read_text()
        for name in ("staged.nova", "query.nova", "projected.nova")
    )
    c = Compiler(code, opt_ranges=True, opt_scans=True, fuse_loops=True)
    (d / "generated.h").write_text(c.build(library=True))
    assert c.info["report"]["record_fusion"] and c.info["project"]["byte_scans"]
    sp.run(
        ["cc", "-O3", "-march=native", "-I", d, "projection.c", "-o", d / "app"],
        cwd=HERE,
        check=True,
    )
    # Force fallback after some fields are already present.
    line = ["0"] * 20
    line[4], line[16], line[17] = "931", "2000", "9"
    text = ",".join(line) + "\r\n"
    line[13] = '"x,y"'
    text += ",".join(line)
    totals = [0] * 24
    totals[9] = 4000
    (d / "control").write_bytes(
        struct.pack("<26Q", len(text), 2, *totals) + text.encode()
    )
    for i in range(2):
        sp.check_output([d / "app", d / "control", str(i)])
    rng = random.Random(5454)
    jobs = list(range(1, 13))
    modes = [0, 1]
    with (d / PATH.name).open("w", newline="") as out:
        w = csv.writer(out, lineterminator="\n")
        w.writerow(["month", "mode", "round", "reps", "ns", "hwm_kib"])
        for r in range(15):
            rng.shuffle(jobs)
            for m in jobs:
                rng.shuffle(modes)
                for i in modes:
                    ns, kb = map(
                        int, sp.check_output([d / "app", d / str(m), str(i)]).split()
                    )
                    w.writerow([m, MODES[i], r, 4, ns, kb])
    PATH.write_bytes((d / PATH.name).read_bytes())


def report():
    with PATH.open() as f:
        rows = list(csv.DictReader(f))
    times = {}
    for m in MODES:
        selected = [x for x in rows if x["mode"] == m]
        times[m] = [
            sum(
                int(x["ns"]) / int(x["reps"]) / 1e6
                for x in selected
                if int(x["round"]) == r
            )
            for r in range(15)
        ]
        print(
            m,
            "ms/year",
            statistics.median(times[m]),
            "median peak KiB/month",
            statistics.median(int(x["hwm_kib"]) for x in selected),
        )
    pairs = list(zip(times["all"], times["three"]))
    print(
        "wins",
        sum(b < a for a, b in pairs),
        "change %",
        100 * statistics.median(b / a - 1 for a, b in pairs),
    )


if __name__ == "__main__":
    if "--run" in sys.argv:
        with tempfile.TemporaryDirectory() as tmp:
            measure(Path(tmp), Path(sys.argv[sys.argv.index("--run") + 1]))
    report()
