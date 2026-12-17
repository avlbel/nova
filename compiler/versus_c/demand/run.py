"""One application, two queries and two storage libraries."""

import csv
import hashlib
import json
import random
import sqlite3
import statistics
import struct
import subprocess as sp
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from readers import CSV, FLAGS, OLD, POSITIONS, columns, compile_app, program

from demand01 import specialize
from nova01 import Compiler

SHA = "b791a2590c9167aa0bd3cb45af3f64101180878cf088c183eae4011e3a654f42"
FORMATS = ("csv", "fixed")
QUERIES = ("query", "daily")


def check_sql(path, sums):
    """Independent, header-based oracle, including empty and padding slots."""
    db = sqlite3.connect(":memory:")
    db.execute(
        "CREATE TABLE flights(month INT, day INT, dep_time TEXT, "
        "flight INT, distance INT, hour INT)"
    )
    with path.open(newline="") as f:
        keys = ("month", "day", "dep_time", "flight", "distance", "hour")
        db.executemany(
            "INSERT INTO flights VALUES (?,?,?,?,?,?)",
            (tuple(row[k] for k in keys) for row in csv.DictReader(f)),
        )
    expected = [[0] * 64 for _ in range(12)]
    for month, slot, miles in db.execute("""
        SELECT month, hour, sum(distance) FROM flights
        WHERE dep_time <> '' AND distance >= 1000 GROUP BY month, hour
        UNION ALL
        SELECT month, 32 + day, sum(distance) FROM flights
        WHERE dep_time <> '' AND flight < 1000 GROUP BY month, day
    """):
        expected[month - 1][slot] = miles
    db.close()
    assert sums == expected


def documents(d, path):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError("Expected the pinned nycflights13 CSV")
    chunks = {fmt: [bytearray() for _ in range(12)] for fmt in FORMATS}
    sums = [[0] * 64 for _ in range(12)]
    for line in raw.splitlines(keepends=True)[1:]:
        data = next(csv.reader([line.decode()]))
        assert len(data) == 20
        i = int(data[2]) - 1
        active = bool(data[4])
        chunks["csv"][i].extend(line)
        values = [int(active)] + [int(data[k]) for k in POSITIONS.values()]
        wire = "".join(f"{v:05d}" for v in values).encode()
        assert len(wire) == 40
        chunks["fixed"][i].extend(wire)
        if active:
            miles = int(data[16])
            if miles >= 1000:
                sums[i][int(data[17])] += miles
            if int(data[11]) < 1000:
                sums[i][32 + int(data[3])] += miles
    check_sql(path, sums)
    with (OLD / "answers.csv").open() as f:
        for i, row in enumerate(csv.DictReader(f)):
            assert sums[i][:24] == [int(row[str(h)]) for h in range(24)]
    for fmt in FORMATS:
        for m, chunk in enumerate(chunks[fmt]):
            (d / f"{fmt}{m}").write_bytes(
                struct.pack("<65Q", len(chunk), *sums[m]) + chunk
            )
    (d / "answers.json").write_text(json.dumps(sums) + "\n")


def build(d):
    stats = {}
    for fmt in FORMATS:
        full, auto, trace = compile_app(fmt)
        assert [x["fields"] for x in trace["sites"]] == [
            ["hour", "miles"],
            ["day", "miles", "number"],
        ]
        for x in trace["sites"]:
            if fmt == "csv":
                x["library_columns"] = columns(set(x["fields"]))
        (d / (fmt + ".json")).write_text(json.dumps(trace, indent=2) + "\n")
        variants = {"full": full, "auto": auto}
        if fmt == "csv":
            manual = CSV + "".join(
                (OLD / name).read_text()
                for name in ("staged.nova", "query.nova", "projected.nova")
            )
            variants["manual"] = Compiler(manual, **FLAGS).build(library=True)
        for mode, code in variants.items():
            (d / "generated.h").write_text(code)
            flags = ["-DMANUAL"] if mode == "manual" else []
            app = d / (fmt + mode)
            sp.run(
                ["cc", "-O3", "-march=native", *flags, "-I", d, "driver.c", "-o", app],
                cwd=HERE,
                check=True,
            )
            stats[app.name] = int(
                sp.check_output(["size", app], text=True).splitlines()[1].split()[0]
            )
    (d / "sizes.json").write_text(json.dumps(stats, indent=2) + "\n")


def measure(d):
    jobs = [(fmt, m, q) for fmt in FORMATS for m in range(12) for q in range(2)]
    rng = random.Random(5501)
    with (d / "results.csv").open("w", newline="") as out:
        w = csv.writer(out, lineterminator="\n")
        w.writerow(
            ["format", "query", "month", "mode", "round", "reps", "ns", "hwm_kib"]
        )
        for r in range(15):
            rng.shuffle(jobs)
            for fmt, m, q in jobs:
                modes = ["full", "auto"]
                if fmt == "csv" and q == 0:
                    modes.append("manual")
                rng.shuffle(modes)
                for mode in modes:
                    ns, kb = map(
                        int,
                        sp.check_output(
                            [d / (fmt + mode), d / f"{fmt}{m}", str(q)]
                        ).split(),
                    )
                    w.writerow([fmt, QUERIES[q], m + 1, mode, r, 4, ns, kb])
            out.flush()
            print(r + 1, flush=True)
    for name in ("results.csv", "sizes.json", "answers.json", "csv.json", "fixed.json"):
        (HERE / name).write_bytes((d / name).read_bytes())


def frontend():
    rng = random.Random(55)
    with (HERE / "frontend.csv").open("w", newline="") as out:
        w = csv.writer(out, lineterminator="\n")
        w.writerow(["format", "mode", "round", "ns"])
        for fmt in FORMATS:
            source, providers = program(fmt)
            for r in range(-1, 15):
                modes = ["full", "auto"]
                rng.shuffle(modes)
                for mode in modes:
                    t = time.perf_counter_ns()
                    if mode == "full":
                        Compiler(source, **FLAGS).build(library=True)
                    else:
                        specialize(source, providers, **FLAGS)
                    elapsed = time.perf_counter_ns() - t
                    if r >= 0:
                        w.writerow([fmt, mode, r, elapsed])


def report():
    with (HERE / "results.csv").open() as f:
        rows = list(csv.DictReader(f))
    for fmt in FORMATS:
        for query in QUERIES:
            times = {}
            for mode in ("full", "auto", "manual"):
                selected = [
                    r
                    for r in rows
                    if (r["format"], r["query"], r["mode"]) == (fmt, query, mode)
                ]
                if not selected:
                    continue
                times[mode] = [
                    sum(
                        int(x["ns"]) / int(x["reps"]) / 1e6
                        for x in selected
                        if int(x["round"]) == r
                    )
                    for r in range(15)
                ]
                print(
                    fmt,
                    query,
                    mode,
                    round(statistics.median(times[mode]), 3),
                    "ms/year",
                    statistics.median(int(x["hwm_kib"]) for x in selected),
                    "KiB",
                )
            pairs = list(zip(times["auto"], times["full"]))
            print(
                "wins",
                sum(x < y for x, y in pairs),
                "paired %",
                round(100 * statistics.median(x / y - 1 for x, y in pairs), 2),
            )
    print((HERE / "sizes.json").read_text())
    with (HERE / "frontend.csv").open() as f:
        rows = list(csv.DictReader(f))
    for fmt in FORMATS:
        for mode in ("full", "auto"):
            print(
                fmt,
                mode,
                "frontend ms",
                round(
                    statistics.median(
                        int(r["ns"]) / 1e6
                        for r in rows
                        if r["format"] == fmt and r["mode"] == mode
                    ),
                    2,
                ),
            )


if __name__ == "__main__":
    if "--run" in sys.argv:
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            documents(d, Path(sys.argv[sys.argv.index("--run") + 1]))
            build(d)
            measure(d)
            frontend()
    report()
