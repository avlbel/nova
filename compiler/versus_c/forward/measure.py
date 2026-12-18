"""Read and validate the saved series by default. --run requires a new directory."""
import argparse
import csv
import os
import random
import statistics as stats
import subprocess as sp
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from versus_c.bounds.measure import BACKENDS, ROUNDS, comparison, read, write
from versus_c.forward.build import build, programs
from versus_c.forward.inputs import manifest
from versus_c.forward.variants import FILTERS, TASKS, headers, initialize


def jobs(inputs):
    rng = random.Random(2202)
    for r in range(1, ROUNDS + 1):
        order = [(task, layout, *variant) for task, layout, *_ in inputs
                 for variant in programs(task)]
        rng.shuffle(order)
        for pos, job in enumerate(order, 1):
            yield r, pos, *job


def costs():
    texts = [h for task in TASKS for mode, h in headers(task)
             if mode in ("stream", "stream_bound")]
    for h in texts:
        initialize(h)
    for r in range(1, ROUNDS + 1):
        start = time.perf_counter_ns()
        for _ in range(50):
            for h in texts:
                initialize(h)
        yield r, len(texts), 50, time.perf_counter_ns() - start


def run(root):
    assert len(os.sched_getaffinity(0)) == 1
    root.mkdir()
    write(root / "sizes.csv", "task cc mode opt text data bss", build(root))
    inputs = list(manifest(root))
    write(root / "inputs.csv", "task layout n bytes sha256 answer reps", inputs)
    write(root / "costs.csv", "round headers reps elapsed_ns", costs())
    commands = {(t, layout): [root / t / (layout + ".bin"), str(n), str(ans), str(reps), str(size)]
                for t, layout, n, size, _, ans, reps in inputs}
    with (root / "results.csv").open("x", newline="") as f:
        out = csv.writer(f, lineterminator="\n")
        out.writerow("round pos task layout cc mode opt reps elapsed_ns peak_kib".split())
        for job in jobs(inputs):
            r, pos, task, layout, cc, mode, opt = job
            if pos == 1:
                f.flush()
                print("round", r, flush=True)
            cmd = commands[task, layout]
            exe = root / task / f"{cc}-{mode}-{opt}"
            elapsed, peak = sp.check_output([exe, *cmd], text=True).split()
            out.writerow([*job, cmd[3], elapsed, peak])


def report(root):
    inputs = list(manifest())
    with (root / "inputs.csv").open() as f:
        assert list(csv.reader(f))[1:] == [list(map(str, row)) for row in inputs]
    sizes = read(root, "sizes.csv")
    assert [(s["task"], s["cc"], s["mode"], s["opt"]) for s in sizes] == [
        (t, *p) for t in TASKS for p in programs(t)]
    cost = read(root, "costs.csv")
    assert [int(r["round"]) for r in cost] == list(range(1, ROUNDS+1))
    print("header pass us/batch", stats.quantiles(
        [int(r["elapsed_ns"]) / int(r["reps"]) / 1000 for r in cost], method="inclusive"))
    reps = {(task, order): n for task, order, *_, n in inputs}
    rows = read(root, "results.csv")
    times, peaks = {}, {}
    for job, row in zip(jobs(inputs), rows, strict=True):
        _, _, task, order, cc, mode, opt = job
        assert list(row.values())[:7] == list(map(str, job))
        assert int(row["reps"]) == reps[task, order]
        assert int(row["elapsed_ns"]) > 0 and int(row["peak_kib"]) > 0
        key = (task, order, cc, opt)
        times.setdefault(key, {}).setdefault(mode, []).append(
            int(row["elapsed_ns"]) / int(row["reps"]) / 1000)
        peaks.setdefault(key, {}).setdefault(mode, []).append(int(row["peak_kib"]))
    print(len(inputs), "inputs", len(sizes), "programs", len(rows), "observations")
    for task, order, *_ in inputs:
        for cc in BACKENDS:
            for opt in ("native", "v3", "scalar"):
                key = (task, order, cc, opt)
                if key not in times:
                    continue
                group = times[key].copy()
                memory = peaks[key].copy()
                if opt == "native":
                    group.update(times[task, order, "rustc", opt])
                    memory.update(peaks[task, order, "rustc", opt])
                print(*key, "us/KiB", " ".join(
                    f"{m}={stats.median(group[m]):.4f}/{stats.median(memory[m])}" for m in sorted(group)))
                for a, b in (("stream", "ir"), ("zero", "stream"), ("stream_bound", "stream"),
                             ("zero_bound", "zero"), ("stream_bound", "bound"),
                             ("zero_bound", "stream_bound"), ("zero_bound", "bound"),
                             ("stream", "record"), ("zero", "record")):
                    if a in group and b in group:
                        comparison(group, a, b)
                primary = next(x for x in ("zero_bound", "stream_bound", "zero", "stream") if x in group)
                for other in ("c", "cpp", "rust", "goose"):
                    if other in group:
                        comparison(group, primary, other)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--run", type=Path)
    action.add_argument("--read", type=Path, default=HERE)
    args = parser.parse_args()
    if args.run:
        run(args.run.resolve())
    report(args.run or args.read)
