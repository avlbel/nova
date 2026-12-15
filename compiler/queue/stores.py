"""Regression and native timing for the main frontend, no entity preprocessor."""

import csv
import random
import statistics
import subprocess as sp
import sys
import tempfile
from pathlib import Path

from build import build
from experiment import inputs
from oracle import model

HERE = Path(__file__).resolve().parent
DRIVER = """
#include <time.h>
static long long now(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) abort();
    return t.tv_sec * 1000000000LL + t.tv_nsec;
}
int main(int argc, char **argv) {
    if (argc != 3) return 1;
    size_t width = atoi(argv[1]), seed = atoi(argv[2]);
    fn_run(500000, 99, width);
    long long t = now();
    size_t hash = fn_run(500000, seed, width);
    printf("%lld %zu\\n", now()-t, hash);
}
"""


def measure(d):
    cases = [(args, model(*args)) for args in inputs()]
    exes = {}
    for trial in (1, 2):
        paths = {
            "array": HERE / f"solutions/nova{trial}/queue.nova",
            "read": HERE / f"entity/trial{trial}/queue.nova",
            "bind": HERE / f"entity/access/bind{trial}.nova",
        }
        for mode, src in paths.items():
            dest = d / f"{mode}{trial}"
            dest.mkdir()
            fn = build(src, dest)
            for args, expected in cases:
                if fn(*args) != expected:
                    raise ValueError((src, args))
            small = dest / "small"
            small.mkdir()
            if build(src, small, cap=8)(5000000, 1741, 7) != 339602863:
                raise ValueError(src)
            exe = dest / "app"
            sp.run(
                ["cc", "-std=c11", "-O3", "-march=native", "-x", "c", "-", "-o", exe],
                input=(dest / "q.c").read_text() + DRIVER,
                text=True,
                check=True,
            )
            exes[mode, trial] = exe
            print(mode, trial, len(cases), "and stress passed", file=sys.stderr)

    rng = random.Random(901)
    rows = csv.writer(sys.stdout, lineterminator="\n")
    rows.writerow("mode trial width round ns hash".split())
    for width in (32, 4096):
        times = {key: [] for key in exes}
        for r in range(15):
            results = set()
            for key in rng.sample(list(exes), len(exes)):
                ns, value = map(
                    int, sp.check_output([exes[key], str(width), str(617 + r)]).split()
                )
                times[key].append(ns / 1e6)
                results.add(value)
                rows.writerow([*key, width, r, ns, value])
            if len(results) != 1:
                raise ValueError((width, r))
        for key in times:
            print(width, *key, round(statistics.median(times[key]), 3), file=sys.stderr)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        measure(Path(tmp))
