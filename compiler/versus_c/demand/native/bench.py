"""Measure checked monthly reports and scale the set of exported queries."""

import csv
import random
import statistics
import subprocess as sp
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))
sys.path.insert(0, str(HERE.parent))
import readers
from run import documents

from native01 import specialize_native
from nova01 import Compiler
from versus_c.demand.native import build

MODES = ("full", "generated", "native")
COUNTS = (1, 2, 4, 8)
FORMATS = ("csv", "fixed")


def queries(count):
    if count == 1:
        return build.APP.split("fn daily(")[0]
    app = build.APP
    for field in ("year", "month", "day", "number", "minute", "miles")[: count - 2]:
        app += f"""
fn sum_{field}(text: String) -> usize {{
    var rows = Array<Flight>()
    if !readFlights(text, &mut rows) {{ return 0 }}
    var i: usize = 0
    var result: usize = 0
    while i < rows.len {{
        result = result + rows[i].{field}
        i = i + 1
    }}
    return result
}}
"""
    return app


def frontend(fmt, count, mode):
    app = queries(count)
    # Include source assembly, analysis and both verification passes. No
    # packaging for nonstandard stacks: the benchmark uses default limits.
    if mode == "generated":
        source, providers = readers.program(fmt, app)
        compiler, trace = readers.specialize(source, providers, **build.FLAGS)
    else:
        source = build.source(fmt, app)
        if mode == "full":
            return Compiler(source, **build.FLAGS).build(library=True)
        compiler, trace = specialize_native(
            source, ["readFlights"], trusted=["readFlights"], **build.FLAGS
        )
    sites = trace["sites"]
    assert len({tuple(s["fields"]) for s in sites}) == count
    assert all(s["target"] != "readFlights" for s in sites)
    return compiler.build(library=True)


def binaries(d, counts):
    with (d / "sizes.csv").open("w", newline="") as out:
        w = csv.writer(out, lineterminator="\n")
        w.writerow(["format", "queries", "mode", "text"])
        for fmt in FORMATS:
            for count in counts:
                for mode in MODES:
                    header = frontend(fmt, count, mode)
                    (d / "generated.h").write_text(header)
                    exe = d / f"{fmt}{mode}{count}"
                    # The one-query driver references only query().
                    code = (HERE.parent / "driver.c").read_text()
                    if count == 1:
                        code = code.replace("which ? fn_daily : fn_query", "fn_query")
                    sp.run(
                        [
                            "cc",
                            "-O3",
                            "-march=native",
                            "-I",
                            d,
                            "-x",
                            "c",
                            "-",
                            "-o",
                            exe,
                        ],
                        input=code,
                        text=True,
                        check=True,
                    )
                    size = (
                        sp.check_output(["size", exe], text=True)
                        .splitlines()[1]
                        .split()[0]
                    )
                    w.writerow([fmt, count, mode, size])
                print(fmt, count, flush=True)


def verify_extra(d, path):
    """Check all six size-only consumers outside the timing driver."""
    import ctypes as ct

    class Text(ct.Structure):
        _fields_ = [("data", ct.c_char_p), ("len", ct.c_size_t)]

    fields = ("year", "month", "day", "number", "minute", "miles")
    names = ("year", "month", "day", "flight", "minute", "distance")
    expected = [[0] * len(fields) for _ in range(12)]
    with path.open(newline="") as f:
        for row in csv.DictReader(f):
            if row["dep_time"]:
                month = int(row["month"]) - 1
                for j, k in enumerate(names):
                    expected[month][j] += int(row[k])
    for fmt in FORMATS:
        for mode in MODES:
            lib = d / f"{fmt}{mode}.so"
            sp.run(
                [
                    "cc",
                    "-O3",
                    "-march=native",
                    "-shared",
                    "-fPIC",
                    "-x",
                    "c",
                    "-",
                    "-o",
                    lib,
                ],
                text=True,
                input=frontend(fmt, 8, mode),
                check=True,
            )
            dll = ct.CDLL(str(lib))
            for i, sums in enumerate(expected):
                data = (d / f"{fmt}{i}").read_bytes()[65 * 8 :]
                for field, value in zip(fields, sums):
                    fn = getattr(dll, "fn_sum_" + field)
                    fn.argtypes = [Text]
                    fn.restype = ct.c_size_t
                    assert fn(Text(data, len(data))) == value, (fmt, mode, i, field)
            print("verified", fmt, mode, flush=True)


def measure(d):
    rng = random.Random(5601)
    jobs = [(fmt, i, q) for fmt in FORMATS for i in range(12) for q in range(2)]
    modes = list(MODES)
    with (d / "results.csv").open("w", newline="") as out:
        w = csv.writer(out, lineterminator="\n")
        w.writerow(["format", "month", "query", "mode", "round", "reps", "ns", "hwm"])
        for r in range(15):
            rng.shuffle(jobs)
            for fmt, i, q in jobs:
                rng.shuffle(modes)
                for mode in modes:
                    ns, kb = sp.check_output(
                        [d / f"{fmt}{mode}2", d / f"{fmt}{i}", str(q)], text=True
                    ).split()
                    w.writerow([fmt, i + 1, q, mode, r, 4, ns, kb])
            out.flush()
            print(r + 1, flush=True)
    jobs = [(fmt, count, mode) for fmt in FORMATS for count in COUNTS for mode in MODES]
    with (d / "frontend.csv").open("w", newline="") as out:
        w = csv.writer(out, lineterminator="\n")
        w.writerow(["format", "queries", "mode", "round", "ns"])
        for r in range(-1, 9):
            rng.shuffle(jobs)
            for fmt, count, mode in jobs:
                start = time.perf_counter_ns()
                frontend(fmt, count, mode)
                elapsed = time.perf_counter_ns() - start
                if r >= 0:
                    w.writerow([fmt, count, mode, r, elapsed])


def report(d):
    def read(name):
        with (d / name).open() as f:
            return list(csv.DictReader(f))

    rows, sizes, costs = map(read, ("results.csv", "sizes.csv", "frontend.csv"))
    assert (len(rows), len(sizes), len(costs)) == (2160, 24, 216)
    for fmt in FORMATS:
        for q in ("0", "1"):
            totals = {}
            for mode in MODES:
                selected = [
                    x
                    for x in rows
                    if (x["format"], x["query"], x["mode"]) == (fmt, q, mode)
                ]
                totals[mode] = [
                    sum(
                        int(x["ns"]) / int(x["reps"]) / 1e6
                        for x in selected
                        if int(x["round"]) == i
                    )
                    for i in range(15)
                ]
                print(
                    fmt,
                    q,
                    mode,
                    round(statistics.median(totals[mode]), 3),
                    statistics.median(int(x["hwm"]) for x in selected),
                )
            for mode in MODES[:2]:
                pairs = [a / b for a, b in zip(totals["native"], totals[mode])]
                print(
                    "vs",
                    mode,
                    sum(r < 1 for r in pairs),
                    round(100 * (statistics.median(pairs) - 1), 2),
                )
    for x in sizes:
        cost = statistics.median(
            int(r["ns"])
            for r in costs
            if all(r[k] == x[k] for k in ("format", "queries", "mode"))
        )
        print(*x.values(), round(cost / 1e6, 2))


if __name__ == "__main__":
    if "--run" in sys.argv:
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            path = Path(sys.argv[sys.argv.index("--run") + 1])
            documents(d, path)
            verify_extra(d, path)
            binaries(d, COUNTS)
            measure(d)
            report(d)
            for name in ("results.csv", "frontend.csv", "sizes.csv"):
                (HERE / name).write_bytes((d / name).read_bytes())
    else:
        report(HERE)
