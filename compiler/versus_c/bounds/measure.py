"""One paired P2.1 series. Reuse loops' driver, ABI, oracles and native kernels."""

import argparse
import csv
import gc
import hashlib
import os
import random
import statistics as stats
import struct
import subprocess as sp
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from ir01 import optimize
from nova01 import Compiler
from versus_c.bounds.proof import decisions, generate
from versus_c.bounds.samples import pair
from versus_c.bounds.survey import sources
from versus_c.count.measure import write
from versus_c.count.proof import generate as p1
from versus_c.loops import run as loops

ROUNDS = 25
FLAGS = ["-O3", "-march=native"]
BACKENDS = {"gcc": "g++", "clang": "clang++"}
BASE = ("plain", "ir", "bound")
FUSED = ("stream", "stream_bound")
CONTROLS = ("c", "cpp", "goose")
TASKS = {"count": 1, "keep": 2, "lines": 6, "full": 1, "filter": 1}


def source(task):
    src = loops.SOURCE
    if task == "single":
        return src
    return src[:src.index("fn count(")] + pair(task == "filter") + src[src.index("fn keep("):]


def headers(task):
    src = source(task)
    yield "plain", Compiler(src).build(True)
    for stream in (False, True) if task != "single" else (False,):
        raw = optimize(src, stream=stream)[0].build(True)
        old, p1_sites = p1(src, stream=stream)
        code, sites = generate(src, stream=stream)
        assert [k for k, _ in sites] == ["count", "keep", "lines"]
        assert ("forwarded=" in code) == stream
        assert ("if(sent)" in code) == (stream and task == "filter")
        if task == "full":
            # Other (uncalled) functions in the translation unit also change.
            assert len(p1_sites) == 1
            def body(h):
                return h.split("size_t fn_count(")[-1].split("size_t fn_keep(")[0]
            assert body(code) == body(old)
        else:
            assert not p1_sites and old == raw
        yield "stream" if stream else "ir", raw
        yield "stream_bound" if stream else "bound", code


def build(d):
    def call(*args):
        sp.run(args, cwd=d, check=True)

    def save(name, code):
        (d / name).write_text(code)

    for task in ("single", "full", "filter"):
        for mode, header in headers(task):
            path = d / f"{task}-{mode}"
            path.mkdir()
            (path / "generated.h").write_text(header)
            for cc in BACKENDS:
                exe = f"{task}-{mode}-{cc}"
                call(cc, *FLAGS, "-std=c11", "-I", path, loops.HERE / "driver.c",
                     loops.HERE / "bridge.c", "-o", exe)
    for task in ("single", "filter"):
        # op 1 after rejecting zero and counting nonnegative values is x > 0.
        for ext in ("c", "goose", "rs"):
            src = (loops.HERE / ("work." + ext)).read_text()
            if task == "filter":
                src = src.replace(">= 0", "> 0")
            save(f"{task}.{ext}", src)
        call("rustc", "--edition=2021", "-Copt-level=3", "-Ctarget-cpu=native",
             "--crate-type=staticlib", task + ".rs", "-o", "kernel.a")
        call("gcc", *FLAGS, loops.HERE / "driver.c", "kernel.a", "-lm", "-ldl",
             "-pthread", "-o", task + "-rust")
        call("goose", "--standalone", "--header", "go.h", "-o", task + "-go.c",
             task + ".goose")
        for cc, cxx in BACKENDS.items():
            call(cc, *FLAGS, "-std=c11", "-c", loops.HERE / "driver.c", "-o", "driver.o")
            call(cc, *FLAGS, "-std=c11", "driver.o", task + ".c", "-o", f"{task}-c-{cc}")
            call(cxx, *FLAGS, "-std=c++17", "-x", "c++", "-c", task + ".c", "-o", "cpp.o")
            call(cxx, "driver.o", "cpp.o", "-o", f"{task}-cpp-{cc}")
            call(cc, *FLAGS, "-I.", "-DGOOSE", loops.HERE / "driver.c", loops.HERE / "bridge.c",
                 task + "-go.c", "-lm", "-ldl", "-pthread", "-o", f"{task}-goose-{cc}")


def inputs():
    rng = random.Random(2101)
    xs = [rng.randrange(-1, 2) for _ in range(262147)]
    lines = bytes(10 if x == 0 else 65 for x in xs)
    for task in TASKS:
        yield task, "mixed", lines if task == "lines" else loops.pack(xs), 9
    yield "count", "short", loops.pack(xs[:33]), 50000
    yield "keep", "grouped", loops.pack(sorted(xs)), 9
    yield "filter", "grouped", loops.pack(sorted(xs)), 9


def reference(task, data):
    if task == "filter":
        return sum(x > 0 for x, in struct.iter_unpack("<i", data)), b""
    return loops.expected(TASKS[task], data)


def programs(task):
    nova = task if task in ("full", "filter") else "single"
    direct = "filter" if task == "filter" else "single"
    for cc in BACKENDS:
        for mode in BASE + (FUSED if nova != "single" else ()):
            yield f"{mode}-{cc}", f"{nova}-{mode}-{cc}"
        for mode in CONTROLS:
            yield f"{mode}-{cc}", f"{direct}-{mode}-{cc}"
    yield "rust", direct + "-rust"


def verify(d):
    samples = list(inputs())
    for task, op in TASKS.items():
        edges = [b"", b"\n", b"a", "Я\n".encode()] if op == 6 else [
            loops.pack(xs) for xs in ([], [0], [1], [-1], [-2**31, 0, 2**31-1])]
        for data in edges + [a for k, _, a, _ in samples if k == task]:
            expected, output = reference(task, data)
            for mode, app in programs(task):
                assert loops.invoke(d / app, op, data) == struct.pack("<Q", expected) + output, (task, mode)


def costs(d):
    # The full set of accepted standalone translation units from #61.
    accepted = {x["source"] for x in read(HERE, "survey.csv") if x["status"] == "ok"}
    corpus = [src for group, name, src in sources() if group == "file"
              and name in accepted]
    graphs = [ir for src in corpus for ir in optimize(src)[1].values()]
    assert len(corpus) == 26 and len(graphs) == 87
    actions = {
        "ir": lambda: [optimize(src)[0].build(True) for src in corpus],
        "p1": lambda: [p1(src, stream=False) for src in corpus],
        "p2": lambda: [generate(src) for src in corpus],
        "scan": lambda: [list(decisions(ir)) for ir in graphs],
    }
    rng = random.Random(2103)
    rows = []
    for action in actions.values():
        action()
    for r in range(ROUNDS):
        for mode in rng.sample(list(actions), len(actions)):
            reps = 50 if mode == "scan" else 1
            gc.collect()
            gc.disable()
            try:
                start = time.perf_counter_ns()
                for _ in range(reps):
                    actions[mode]()
                ns = time.perf_counter_ns() - start
            finally:
                gc.enable()
            rows.append([mode, r, reps, ns])
    write(d / "costs.csv", "mode round reps elapsed_ns", rows)


def jobs():
    for task, order, data, reps in inputs():
        expected = reference(task, data)[0]
        for mode, app in programs(task):
            yield (task, order, mode), (app, data, expected, reps)


def run(d):
    assert len(os.sched_getaffinity(0)) == 1
    d.mkdir()
    build(d)
    verify(d)
    costs(d)
    cases = dict(jobs())
    rng = random.Random(2102)
    rows = []
    for r in range(ROUNDS):
        for key in rng.sample(list(cases), len(cases)):
            app, data, expected, reps = cases[key]
            ns, kb, got = map(int, loops.invoke(d / app, TASKS[key[0]], data, reps).split())
            assert got == expected
            rows.append([*key, r, reps, ns, kb])
        print("round", r + 1, flush=True)
    write(d / "results.csv", "task order mode round reps elapsed_ns peak_kib", rows)
    write(d / "inputs.csv", "task order bytes answer sha256", manifest())


def manifest():
    for task, order, data, _ in inputs():
        yield [task, order, len(data), reference(task, data)[0], hashlib.sha256(data).hexdigest()]


def read(d, file):
    with (d / file).open() as f:
        return list(csv.DictReader(f))


def comparison(times, a, b):
    delta = [100 * (x/y - 1) for x, y in zip(times[a], times[b])]
    q1, med, q3 = stats.quantiles(delta, method="inclusive")
    print(a, "/", b, f"{med:+.2f}% [{q1:+.2f}, {q3:+.2f}]", sum(x < 0 for x in delta))


def report(d):
    with (d / "inputs.csv").open() as f:
        assert list(csv.reader(f))[1:] == [list(map(str, row)) for row in manifest()]
    timings = {}
    costs = read(d, "costs.csv")
    for mode in ("ir", "p1", "p2", "scan"):
        rows = [r for r in costs if r["mode"] == mode]
        assert [int(r["round"]) for r in rows] == list(range(ROUNDS))
        timings[mode] = [int(x["elapsed_ns"]) / int(x["reps"]) / 1e6 for x in rows]
        print(mode, "ms/corpus", stats.median(timings[mode]))
    comparison(timings, "p2", "ir")
    comparison(timings, "p2", "p1")
    cases = dict(jobs())
    rows = read(d, "results.csv")
    assert len(rows) == ROUNDS * len(cases)
    rng = random.Random(2102)
    times = {key: [] for key in cases}
    peaks = {key: [] for key in cases}
    for r in range(ROUNDS):
        for i, key in enumerate(rng.sample(list(cases), len(cases))):
            row = rows[r * len(cases) + i]
            assert tuple(row[k] for k in ("task", "order", "mode")) == key
            assert int(row["round"]) == r and int(row["reps"]) == cases[key][-1]
            times[key].append(int(row["elapsed_ns"]) / int(row["reps"]) / 1e3)
            peaks[key].append(int(row["peak_kib"]))
            assert times[key][-1] > 0 and peaks[key][-1] > 0
    for task, order, _, _ in inputs():
        print(task, order, "us/call and peak KiB")
        t = {m: times[task, order, m] for m, _ in programs(task)}
        for mode, values in t.items():
            print(mode, round(stats.median(values), 4), stats.median(peaks[task, order, mode]))
        for cc in BACKENDS:
            comparison(t, "bound-" + cc, "ir-" + cc)
            if task in ("filter", "full"):
                comparison(t, "stream_bound-" + cc, "stream-" + cc)
                comparison(t, "stream_bound-" + cc, "bound-" + cc)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path)
    parser.add_argument("--read", type=Path, default=HERE)
    args = parser.parse_args()
    if args.run:
        run(args.run.resolve())
    report(args.run or args.read)
