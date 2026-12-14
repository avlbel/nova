"""Linux x86-64. Run from any directory, redirect stdout to CSV."""
import argparse
import csv
import random
import subprocess as sp
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
TASKS = ["scan", "compact", "pair", "scratch", "pool"]
FLAGS = ["cc", "-std=c11", "-O3", "-march=native"]


def run(d, ranges=False):
    nova = d / "nova.c"
    sp.run([sys.executable, "../nova01.py", "--library", "--emit-c", "work.nova",
            "-o", nova], cwd=HERE, check=True)
    builds = {"c": ["work.c"], "reuse": ["-DREUSE", "work.c"], "nova": [nova]}
    if ranges:
        fast = d / "ranges.c"
        sp.run([sys.executable, "../nova01.py", "--library", "--opt-ranges",
                "--emit-c", "work.nova", "-o", fast], cwd=HERE, check=True)
        builds["ranges"] = [fast]
    for name, sources in builds.items():
        sp.run(FLAGS + ["driver.c", *sources, "-o", d / name], cwd=HERE, check=True)
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow("task round build first digest cold_ns warm20_ns hwm_kib peak_kib rss_kib".split())
    rng = random.Random(42)
    for r in range(21 if ranges else 11):
        for k in rng.sample(range(len(TASKS)), len(TASKS)):
            ref = None
            for name in rng.sample(list(builds), len(builds)):
                row = sp.check_output([d / name, str(k), str(r + 7)], text=True).split()
                if ref is not None and row[:2] != ref:
                    raise RuntimeError((TASKS[k], r, name, ref, row))
                ref = row[:2]
                writer.writerow([TASKS[k], r, name, *row])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--ranges", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp), args.ranges)
