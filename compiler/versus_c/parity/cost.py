"""One batch per measurement. Compare complete generation and selection on ready IR."""
import argparse
import gc
import os
import random
import statistics as stats
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from versus_c.bounds.measure import comparison, read, write
from versus_c.parity.survey import MODES, flow01, lookup01, optimize, sha, sources

GROUPS = ("file", "assembly", "variants")
REPS = {"ir": 1, "lookup": 1, "stream": 1, "select": 50, "plan": 50, "both": 50}


def batches(root):
    units = read(root, "units.csv")
    batches = {g: [] for g in GROUPS}
    for row, (g, key, src, _) in zip(units, sources(), strict=True):
        assert (g, key, sha(src)) == (row["group"], row["source"], row["sha256"])
        if row["status"] == "ok":
            batches[g if g in GROUPS else "variants"].append(src)
    return batches


def schedule():
    rng = random.Random(2301)
    for r in range(26):
        jobs = [(g, m) for g in GROUPS for m in REPS]
        rng.shuffle(jobs)
        for pos, (g, m) in enumerate(jobs, 1):
            yield r, pos, g, m, REPS[m]


def measure(root):
    texts = batches(root)
    graphs = {g: [ir for src in batch for ir in optimize(src)[1].values()]
              for g, batch in texts.items()}
    for job in schedule():
        r, pos, group, mode, reps = job
        if pos == 1:
            print("round", r, flush=True)
        batch, ready = texts[group], graphs[group]
        gc.collect()
        gc.disable()
        try:
            start = time.perf_counter_ns()
            if mode in MODES:
                # optimize itself calls final.build(True).
                for src in batch:
                    optimize(src, **MODES[mode])
            else:
                for _ in range(reps):
                    for ir in ready:
                        if mode != "plan":
                            lookup01.select(ir)
                        if mode != "select":
                            flow01.plan(ir)
            elapsed = time.perf_counter_ns() - start
        finally:
            gc.enable()
        if r:
            yield *job, elapsed


def report(root):
    groups = {g: {m: [] for m in REPS} for g in GROUPS}
    rows = read(root, "costs.csv")
    for job, row in zip((j for j in schedule() if j[0]), rows, strict=True):
        assert list(row.values())[:-1] == list(map(str, job))
        _, _, g, m, n = job
        groups[g][m].append(int(row["elapsed_ns"]) / n / 1e6)
    for g, times in groups.items():
        print(g, "ms per batch", {m: round(stats.median(v), 4) for m, v in times.items()})
        for a, b in [("stream", "lookup"), ("lookup", "ir"), ("stream", "ir"),
                     ("plan", "select"), ("both", "plan")]:
            comparison(times, a, b)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path)
    args = parser.parse_args()
    if args.run:
        assert len(os.sched_getaffinity(0)) == 1
        write(args.run / "costs.csv", "round pos group mode reps elapsed_ns", measure(args.run))
    report(args.run or HERE)
