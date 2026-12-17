"""Checked monthly flight reports from an exact nycflights13 CSV snapshot."""

import csv
import hashlib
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

SHA = "b791a2590c9167aa0bd3cb45af3f64101180878cf088c183eae4011e3a654f42"
MODES = ("staged", "auto", "direct", "c", "cpp", "rust", "goose")
STAGES = ("kernel", "csv", "pure")


def documents(d, path):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError("Expected the pinned nycflights13 CSV")
    lines = raw.splitlines(keepends=True)
    names = next(csv.reader([lines[0].decode()]))
    chunks = [bytearray() for _ in range(12)]
    answers = [[0] * 24 for _ in range(12)]
    stats = [[0, 0, 0] for _ in range(12)]
    for line in lines[1:]:
        data = next(csv.reader([line.decode()]))
        assert len(data) == len(names) == 20
        row = dict(zip(names, data))
        i = int(row["month"]) - 1
        chunks[i].extend(line)
        stats[i][0] += 1
        if row["dep_time"]:
            stats[i][1] += 1
            if int(row["distance"]) >= 1000:
                stats[i][2] += 1
                answers[i][int(row["hour"])] += int(row["distance"])
    with (d / "answers.csv").open("w", newline="") as out:
        w = csv.writer(out, lineterminator="\n")
        w.writerow(["month", "bytes", "rows", "departed", "selected", *range(24)])
        for i, chunk in enumerate(chunks):
            w.writerow([i + 1, len(chunk), *stats[i], *answers[i]])
            (d / str(i + 1)).write_bytes(
                struct.pack("<26Q", len(chunk), stats[i][0], *answers[i]) + chunk
            )


def build(d):
    def call(*args):
        sp.run(args, cwd=HERE, check=True)

    flags = ["-O3", "-march=native"]
    cc = ["cc", *flags, "-I", d, "driver.c"]
    source = (
        (HERE.parents[1] / "examples/v01/csv.nova").read_text().split("fn main(")[0]
    )
    for mode in MODES[:3]:
        code = (
            source
            + (
                HERE / ("direct.nova" if mode == "direct" else "staged.nova")
            ).read_text()
            + (HERE / "query.nova").read_text()
        )
        c = Compiler(code, opt_ranges=True, opt_scans=True, fuse_loops=mode != "staged")
        (d / "generated.h").write_text(c.build(library=True))
        assert bool(c.info["report"].get("record_fusion")) == (mode == "auto")
        call(*cc, "-DNOVA", "nova.c", "-o", d / mode)
    call(*cc, "kernel.c", "-o", d / "c")
    call("g++", "-x", "c++", "-std=c++17", *flags, "-c", "kernel.c", "-o", d / "cpp.o")
    call(*cc, d / "cpp.o", "-lstdc++", "-o", d / "cpp")
    call(
        "rustc",
        "--edition=2021",
        "-Copt-level=3",
        "-Ctarget-cpu=native",
        "--crate-type=staticlib",
        "kernel.rs",
        "-o",
        d / "rust.a",
    )
    call(*cc, d / "rust.a", "-lm", "-ldl", "-lpthread", "-o", d / "rust")
    (d / "query.goose").write_text(
        (HERE.parent / "csv/study/skip.goose").read_text()
        + "\n"
        + (HERE / "kernel.goose").read_text()
    )
    call(
        "goose",
        "--standalone",
        "--header",
        d / "go.h",
        "-o",
        d / "go.c",
        d / "query.goose",
    )
    call(*cc, "-DGOOSE", d / "go.c", "-lm", "-ldl", "-lpthread", "-o", d / "goose")


def measure(d):
    rng = random.Random(5413)
    months = list(range(1, 13))
    modes = list(MODES)
    with (d / "results.csv").open("w", newline="") as out:
        w = csv.writer(out, lineterminator="\n")
        w.writerow(["month", "mode", "stage", "round", "reps", "ns", "hwm_kib"])
        for r in range(15):
            rng.shuffle(months)
            for m in months:
                rng.shuffle(modes)
                for mode in modes:
                    rows = sp.check_output(
                        [d / mode, d / str(m)], text=True
                    ).splitlines()
                    assert len(rows) == (3 if mode in MODES[:3] else 2)
                    for line in rows:
                        stage, reps, ns, kb = map(int, line.split())
                        w.writerow([m, mode, STAGES[stage], r, reps, ns, kb])
            out.flush()
            print(r + 1, flush=True)
    for name in ("results.csv", "answers.csv"):
        (HERE / name).write_bytes((d / name).read_bytes())


def report():
    data = {}
    with (HERE / "results.csv").open() as f:
        for r in csv.DictReader(f):
            data.setdefault((r["stage"], r["mode"], int(r["round"])), {})[
                int(r["month"])
            ] = int(r["ns"]) / int(r["reps"]) / 1e6
    for stage in STAGES:
        totals = {
            mode: [sum(data[stage, mode, i].values()) for i in range(15)]
            for mode in MODES
            if (stage, mode, 0) in data
        }
        print(
            stage,
            "ms/year",
            {m: round(statistics.median(t), 3) for m, t in totals.items()},
        )
        for m in ("staged", "direct"):
            pairs = list(zip(totals["auto"], totals[m]))
            print(
                "auto vs",
                m,
                round(100 * statistics.median(a / b - 1 for a, b in pairs), 2),
                "%",
                sum(a < b for a, b in pairs),
                "/ 15",
            )


if __name__ == "__main__":
    if "--run" in sys.argv:
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            documents(d, Path(sys.argv[sys.argv.index("--run") + 1]))
            build(d)
            measure(d)
    report()
