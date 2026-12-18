"""P1. No arguments: validate and report the saved series. --run needs a new directory."""

import argparse
import csv
import gc
import hashlib
import os
import random
import statistics as stats
import subprocess as sp
import sys
import time
from array import array
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from ir01 import optimize
from versus_c.count.proof import generate, increments
from versus_c.stream.measure import TASKS, answer

TASK_NAMES = ("simple", "summary")
NOVA = ("ir", "stream", "ir_bound", "bound", "diagnostic")
MODES = NOVA + ("c", "cpp", "c_if", "c_check", "rust", "goose")
SCALAR = ("stream", "bound", "c", "c_check")
ORDERS = ("original", "grouped", "periodic", "shuffled", "short")
ROUNDS = 25
FLAGS = ["-O3", "-march=native"]
KERNEL = (HERE.parent / "stream/kernel.c").read_text()


def write(path, fields, rows):
    with path.open("x", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(fields.split())
        writer.writerows(rows)


def orders():
    state = 61
    events = []
    for _ in range(1_000_000):
        state = (state * 1664525 + 1013904223) % 2**32
        events.append(state)
    yield "original", events
    low = [v for v in events if v % 251 < 100]
    high = [v for v in events if v % 251 >= 100]
    yield "grouped", low + high
    # Repeat T F T F T as long as both groups permit. Preserve every event.
    n = min(len(low)//2, len(high)//3)
    periodic = []
    for i in range(n):
        periodic.extend((high[3*i], low[2*i], high[3*i+1], low[2*i+1], high[3*i+2]))
    yield "periodic", periodic + high[3*n:] + low[2*n:]
    shuffled = events.copy()
    random.Random(6102).shuffle(shuffled)
    yield "shuffled", shuffled
    yield "short", events[:4096]


def inputs(d):
    assert sys.byteorder == "little" and array("Q").itemsize == 8
    for order, events in orders():
        data = array("Q", events).tobytes()
        if d:
            (d / order).write_bytes(data)
        keys = [x % 251 for x in events]
        hits = sum(k >= 100 for k in keys)
        base = max(keys) + hits
        h = 0
        for k in keys:
            h = (h * 31 + k) % 1000003
        simple = base + sum(keys)
        if order == "original":
            original = simple
            assert simple == answer("simple", len(keys))
            assert base + h == answer("summary", len(keys))
        elif order != "short":
            assert simple == original
        yield [order, len(events), hits, simple, base + h, hashlib.sha256(data).hexdigest()]


def nova(task, mode):
    src = TASKS[task][0]
    code, sites = generate(src, stream=mode not in ("ir", "ir_bound"),
                           prove=mode in ("bound", "ir_bound"))
    assert ("forwarded=" in code) == (mode not in ("ir", "ir_bound"))
    if mode in ("bound", "ir_bound"):
        assert sites == [("summary", "15:37")]
    if mode == "diagnostic":
        # Deliberately manual control, confined to these two fixed #61 sources.
        line = 'check(t26<=SIZE_MAX-((size_t)UINT64_C(1)),"overflow","15:37");'
        assert code.count(line) == 2
        code = code.replace(line, "")
    return code


def build(d, task, mode):
    path = d / f"{task}-{mode}"
    path.mkdir()
    mode = mode.removesuffix("_novec")
    flags = FLAGS + (["-fno-tree-vectorize"] if path.name.endswith("_novec") else [])

    def call(*args):
        sp.run(args, cwd=path, check=True)

    if mode == "rust":
        call("rustc", "--edition=2021", "--cfg", task, "-Copt-level=3",
             "-Ctarget-cpu=native", "--crate-type=staticlib", HERE / "work.rs",
             "-o", "kernel.a")
        call("cc", "../driver.o", "kernel.a", "-lm", "-ldl", "-lpthread", "-o", "app")
        (path / "kernel.a").unlink()
    elif mode == "goose":
        src = (HERE / "work.goose").read_text()
        if task == "simple":
            src = src.replace("(hash * 31 + k) % 1000003", "hash + k")
        (path / "work.goose").write_text(src)
        call("goose", "--standalone", "--header", "go.h", "-o", "go.c", "work.goose")
        call("cc", *flags, "-I.", "-DGOOSE", HERE / "driver.c", HERE / "bridge.c", "go.c",
             "-lm", "-ldl", "-lpthread", "-o", "app")
    else:
        lang = ["g++", "-x", "c++", "-std=c++17"] if mode == "cpp" else ["cc", "-std=c11"]
        kernel = KERNEL
        if mode in NOVA:
            (path / "generated.h").write_text(nova(task, mode))
            flags += ["-DNOVA"]
        if mode in ("c_if", "c_check"):
            check = "if(count==SIZE_MAX) abort();" if mode == "c_check" else ""
            kernel = "#include <stdint.h>\n#include <stdlib.h>\n" + kernel.replace(
                "count+=k>=100;", "if(k>=100) { " + check + " ++count; }")
        (path / "kernel.c").write_text(kernel)
        call(*lang, *flags, "-D" + task.upper(), "-fopt-info-vec-all=vector.txt",
             "-c", "kernel.c", "-o", "kernel.o")
        call(lang[0], "../driver.o", "kernel.o", "-o", "app")
    exe = path / "app"
    with (path / "asm.txt").open("w") as out:
        for symbol in ["run", "fn_summary", "report"]:
            sp.run(["objdump", "-d", "-Mintel", "--no-show-raw-insn",
                    "--disassemble=" + symbol, "app"], cwd=path, stdout=out, check=True)
    return exe


def cases():
    for task in TASK_NAMES:
        for order in ORDERS:
            for mode in MODES:
                yield task, order, mode
        if task == "simple":
            for mode in SCALAR:
                yield task, "original", mode + "_novec"


def costs(d):
    # Repeated Python generation vs the extra IR scan alone. No native compiler.
    rows = []
    rng = random.Random(6103)
    for task in TASK_NAMES:
        src = TASKS[task][0]
        _, graphs = optimize(src, stream=True)
        actions = {
            "stream": lambda: generate(src, prove=False),
            "bound": lambda: generate(src),
            "scan": lambda: list(increments(graphs["summary"])),
        }
        modes = list(actions)
        for action in actions.values():
            action()
        for r in range(ROUNDS):
            rng.shuffle(modes)
            for mode in modes:
                reps = 100 if mode == "scan" else 3
                action = actions[mode]
                gc.collect()
                gc.disable()
                try:
                    start = time.perf_counter_ns()
                    for _ in range(reps):
                        action()
                    elapsed = time.perf_counter_ns() - start
                finally:
                    gc.enable()
                rows.append([task, mode, r, reps, elapsed])
    write(d / "costs.csv", "task mode round reps elapsed_ns", rows)


def run(d):
    assert len(os.sched_getaffinity(0)) == 1
    d.mkdir()
    cases_data = list(inputs(d))
    write(d / "inputs.csv", "order n hits simple summary sha256", cases_data)
    args = {}
    for order, n, _, simple, summary, _ in cases_data:
        for task, expected in zip(TASK_NAMES, [simple, summary]):
            args[task, order] = [d / order, str(n), str(expected), "1024" if n < 10000 else "7"]
    sp.run(["cc", *FLAGS, "-std=c11", "-c", HERE / "driver.c", "-o", d / "driver.o"], check=True)
    programs = {}
    empty = d / "empty"
    empty.touch()
    single = d / "single"
    single.write_bytes(array("Q", [100]).tobytes())
    for task, _, mode in cases():
        if (task, mode) not in programs:
            exe = programs[task, mode] = build(d, task, mode)
            for data, n, expected in [(empty, "0", "0"), (single, "1", "201")]:
                sp.check_output([exe, data, n, expected, "1"])
    for task in TASK_NAMES:
        for file in ("generated.h", "kernel.o"):
            assert (d / (task + "-bound") / file).read_bytes() == (
                d / (task + "-diagnostic") / file).read_bytes()

    costs(d)
    rng = random.Random(6101)
    jobs = list(cases())
    rows = []
    for r in range(ROUNDS):
        rng.shuffle(jobs)
        for task, order, mode in jobs:
            params = args[task, order]
            ns, kib = sp.check_output([programs[task, mode], *params], text=True).split()
            rows.append([task, order, mode, r, params[-1], ns, kib])
        print("round", r + 1, flush=True)
    write(d / "results.csv", "task order mode round reps elapsed_ns peak_kib", rows)


def report(d):
    with (d / "costs.csv").open() as f:
        costs = list(csv.DictReader(f))
    for task in TASK_NAMES:
        for mode in ("stream", "bound", "scan"):
            sample = [x for x in costs if x["task"] == task and x["mode"] == mode]
            assert [int(x["round"]) for x in sample] == list(range(ROUNDS))
            print(task, mode, "us", round(stats.median(
                int(x["elapsed_ns"]) / int(x["reps"]) / 1000 for x in sample), 2))
    with (d / "results.csv").open() as f:
        rows = list(csv.DictReader(f))
    jobs = list(cases())
    assert len(rows) == ROUNDS * len(jobs)
    rng = random.Random(6101)
    times = {key: [] for key in jobs}
    peaks = {key: [] for key in jobs}
    for r in range(ROUNDS):
        rng.shuffle(jobs)
        for key, row in zip(jobs, rows[r*len(jobs):(r+1)*len(jobs)]):
            assert [*key, str(r)] == [row[x] for x in ("task", "order", "mode", "round")]
            reps = int(row["reps"])
            assert reps == (1024 if key[1] == "short" else 7)
            times[key].append(int(row["elapsed_ns"]) / reps / 1e6)
            peaks[key].append(int(row["peak_kib"]))
            assert times[key][-1] > 0 and peaks[key][-1] > 0
    for task in TASK_NAMES:
        for order in ORDERS:
            print(task, order, "median ms, peak KiB, paired % vs stream [Q1 Q3], wins")
            base = times[task, order, "stream"]
            for key, values in times.items():
                if key[:2] != (task, order):
                    continue
                delta = [(a/b-1)*100 for a, b in zip(values, base)]
                q1, med, q3 = stats.quantiles(delta, method="inclusive")
                print(key[2], round(stats.median(values), 6), stats.median(peaks[key]),
                      f"{med:+.2f} [{q1:+.2f} {q3:+.2f}]", sum(x < 0 for x in delta))

            if order == "original":
                for mode, ref in [("stream", "ir"), ("ir_bound", "ir"), ("bound", "ir_bound"),
                                  ("c_check", "c_if"), *[("bound", m) for m in ("c", "cpp", "rust", "goose")]]:
                    ratios = [a / b for a, b in zip(times[task, order, mode], times[task, order, ref])]
                    print(mode, "/", ref, "quartiles", [round(x, 4) for x in
                          stats.quantiles(ratios, method="inclusive")], "wins", sum(x < 1 for x in ratios))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path)
    parser.add_argument("--read", type=Path, default=HERE)
    parser.add_argument("--verify-inputs", action="store_true")
    args = parser.parse_args()
    if args.run:
        run(args.run.resolve())
    data = args.run or args.read
    if args.verify_inputs:
        with (data / "inputs.csv").open() as f:
            assert list(csv.reader(f))[1:] == [list(map(str, row)) for row in inputs(None)]
    report(data)
