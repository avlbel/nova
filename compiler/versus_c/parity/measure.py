"""Time the shared lookup and a competition for the single fusion slot."""
import argparse
import csv
import hashlib
import os
import random
import statistics as stats
import struct
import subprocess as sp
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from versus_c.bounds.measure import BACKENDS, comparison, read, write
from versus_c.parity.samples import competition
from versus_c.parity.survey import MODES, optimize
from versus_c.propagate.run import HERE as BASE, source

TASKS = {"small_table": 65, "large_table": 4096, "filter_first": 65}
FLAGS = ["-O3", "-march=native"]
LIBS = ["-ldl", "-lm", "-pthread"]


def inputs(root=None):
    rng = random.Random(5801)
    events = [0, 64, 65, 4095, 4096, 2**64-1] + [rng.getrandbits(64) for _ in range(999994)]
    grouped = sorted(events, key=lambda x: x % 2)
    tables = {n: [rng.randrange(10001) for _ in range(3*n-1)] for n in (65, 4096)}
    for task, channels in TASKS.items():
        w = tables[channels]
        for order, rows in (("mixed", events), ("grouped", grouped), ("short", events[:32768])):
            answer = sum(w[3*(x % channels)+1] for x in rows)
            if task == "filter_first":
                answer += sum(x % 2 for x in rows)
            raw = struct.pack(f"<{3+len(rows)+len(w)}Q", len(rows), len(w), answer, *rows, *w)
            if root:
                (root / f"{task}-{order}.bin").write_bytes(raw)
            yield task, order, len(rows), len(w), answer, hashlib.sha256(raw).hexdigest()


def programs():
    for cc in BACKENDS:
        for mode in (*MODES, "c", "cpp", "goose"):
            yield cc, mode
    yield "rustc", "rust"


def build(root):
    for task, channels in TASKS.items():
        d = root / task
        d.mkdir()

        def call(*args):
            sp.run(args, cwd=d, check=True)

        src = source("work.nova", channels)
        c = source("work.c", channels)
        rust = source("work.rs", channels)
        goose = source("work.goose", channels).split("export fn report(")[0] + source("direct.goose", channels)
        if task == "filter_first":
            src = competition()
            c = c.replace("result+=weights", "result+=(events[i]%2)+weights")
            rust = rust.replace("|&x| weights", "|&x| (x%2)+weights")
            goose = goose.replace("sum += weights", "sum += (events[i] % 2) + weights")
        for mode, flags in MODES.items():
            compiler, _ = optimize(src, **flags)
            trace = compiler.trace["report"]
            assert trace["storage_bits"] == (8 if channels == 65 else 16)
            assert trace["fused"] == (mode != "ir")
            (d / mode).mkdir()
            (d / mode / "generated.h").write_text(compiler.build(True))
        (d / "work.c").write_text(c)
        (d / "work.rs").write_text(rust)
        (d / "work.goose").write_text(goose)
        call("rustc", "--edition=2021", "--cfg", "direct", "-Copt-level=3",
             "-Ctarget-cpu=native", "--crate-type=staticlib", "work.rs", "-o", "rust.a")
        call("goose", "--standalone", "--header", "go.h", "-o", "go.c", "work.goose")
        for cc, mode in programs():
            exe = d / f"{cc}-{mode}"
            driver = HERE / "driver.c"
            bridge = BASE / "bridge.c"
            direct = ["-DDIRECT", f"-DCHANNELS={channels}"]
            if mode == "rust":
                call("gcc", *FLAGS, driver, "rust.a", *LIBS, "-o", exe)
            elif mode == "goose":
                call(cc, *FLAGS, "-DGOOSE", "-I.", driver, bridge, "go.c", *LIBS, "-o", exe)
            elif mode == "cpp":
                call(cc, *FLAGS, "-std=c11", "-c", driver, "-o", "driver.o")
                call(BACKENDS[cc], *FLAGS, "-std=c++17", "-x", "c++", *direct, "-c",
                     "work.c", "-o", "cpp.o")
                call(BACKENDS[cc], "driver.o", "cpp.o", "-o", exe)
            elif mode == "c":
                call(cc, *FLAGS, "-std=c11", *direct, driver, "work.c", "-o", exe)
            else:
                call(cc, *FLAGS, "-std=c11", "-I", mode, driver, bridge, "-o", exe)
            size = sp.check_output(["size", exe], text=True).splitlines()[1].split()
            yield task, cc, mode, *size[:3], hashlib.sha256(exe.read_bytes()).hexdigest()


def schedule():
    rng = random.Random(2302)
    for r in range(1, 26):
        jobs = [(t, layout, cc, m) for t in TASKS for layout in ("mixed", "grouped", "short")
                for cc, m in programs()]
        rng.shuffle(jobs)
        for pos, job in enumerate(jobs, 1):
            yield r, pos, *job


def timings(root):
    for job in schedule():
        r, pos, task, order, cc, mode = job
        if pos == 1:
            print("round", r, flush=True)
        exe = root / task / f"{cc}-{mode}"
        raw = root / f"{task}-{order}.bin"
        yield *job, *sp.check_output([exe, raw], text=True).split()


def report(root):
    with (root / "inputs.csv").open() as f:
        assert list(csv.reader(f))[1:] == [list(map(str, row)) for row in inputs()]
    sizes = read(root, "sizes.csv")
    assert [(r["task"], r["cc"], r["mode"]) for r in sizes] == [
        (t, cc, m) for t in TASKS for cc, m in programs()]
    digests = {(r["task"], r["cc"], r["mode"]): r["sha256"] for r in sizes}
    times, peaks = {}, {}
    rows = read(root, "results.csv")
    for job, row in zip(schedule(), rows, strict=True):
        assert list(row.values())[:6] == list(map(str, job))
        _, _, task, order, cc, mode = job
        reps = int(row["reps"])
        assert reps == (96 if order == "short" else 5)
        assert int(row["elapsed_ns"]) > 0 and int(row["peak_kib"]) > 0
        key = (task, order, cc)
        times.setdefault(key, {}).setdefault(mode, []).append(int(row["elapsed_ns"])/reps/1000)
        peaks.setdefault(key, {}).setdefault(mode, []).append(int(row["peak_kib"]))
    print(len(rows), "observations")
    for task in TASKS:
        for cc in BACKENDS:
            equal = digests[task, cc, "lookup"] == digests[task, cc, "stream"]
            print(task, cc, "identical binaries", equal)
            for order in ("mixed", "grouped", "short"):
                t, p = [data[task, order, cc] | data[task, order, "rustc"] for data in (times, peaks)]
                print(task, cc, order, "us/KiB", " ".join(
                    f"{m}={stats.median(t[m]):.2f}/{stats.median(p[m])}" for m in sorted(t)))
                comparison(t, "lookup", "ir")
                for m in ("lookup", "ir", "c", "cpp", "rust", "goose"):
                    comparison(t, "stream", m)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path)
    args = parser.parse_args()
    if args.run:
        assert len(os.sched_getaffinity(0)) == 1
        root = args.run.resolve()
        root.mkdir()
        write(root / "inputs.csv", "task order n m answer sha256", inputs(root))
        write(root / "sizes.csv", "task cc mode text data bss sha256", build(root))
        write(root / "results.csv", "round pos task order cc mode reps elapsed_ns peak_kib", timings(root))
    report(args.run or HERE)
