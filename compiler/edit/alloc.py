"""Linux x86-64, run from compiler/edit. No link-time optimization."""
import csv
import os
import random
import statistics
import subprocess as sp
import sys
import tempfile
from pathlib import Path

rng = random.Random(305)
out = csv.writer(sys.stdout, lineterminator="\n")
out.writerow("elements mode round calls first_ns series_ns digest minor_faults".split())
with tempfile.TemporaryDirectory() as d:
    exe = Path(d)/"alloc"
    sp.run(["cc", "-std=c11", "-O3", "-march=native", "alloc.c", "kernel.c",
            "-o", exe], check=True)
    for n, reps in [(32, 500000), (4096, 2500), (800000, 12)]:
        times = {key: [] for key in ["malloc", "cache", "stack", "retain"]}
        for r in range(15):
            digests = set()
            for mode in rng.sample(range(4), 4):
                label = list(times)[mode]
                env = os.environ.copy()
                if label == "retain":
                    env.update(MALLOC_MMAP_THRESHOLD_="33554432", MALLOC_TRIM_THRESHOLD_="33554432")
                    mode = 0
                first, series, digest, faults = map(int, sp.check_output(
                    [exe, str(mode), str(n), str(reps)], env=env).split())
                digests.add(digest)
                times[label].append((first, series/reps))
                out.writerow([n, label, r, reps, first, series, digest, faults])
            if len(digests) != 1:
                raise ValueError((n, r))
        for label, rows in times.items():
            first, warm = zip(*rows)
            print(n, label, statistics.median(first), statistics.quantiles(warm, n=4),
                  file=sys.stderr)
