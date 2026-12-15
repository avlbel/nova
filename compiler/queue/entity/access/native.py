"""Standalone confirmation: no ctypes, shared library or LTO."""
import csv
import random
import statistics
import subprocess as sp
import tempfile
from pathlib import Path
from access import emit

DRIVER = """
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
extern size_t fn_run(size_t, size_t, size_t);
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
rng = random.Random(901)
with tempfile.TemporaryDirectory() as tmp, open("native.csv", "w") as out:
    d = Path(tmp)
    rows = csv.writer(out, lineterminator="\n")
    rows.writerow("mode trial width round ns hash text_bytes".split())
    exes = {}
    for trial in (1, 2):
        for mode in ("plain", "old", "allinline", "fields"):
            exe = d / f"{mode}{trial}"
            sp.run(["cc", "-std=c11", "-O3", "-march=native", "-x", "c",
                    "-", "-o", exe], input=emit(trial, mode)+DRIVER, text=True, check=True)
            size = int(sp.check_output(["size", exe]).splitlines()[1].split()[0])
            exes[mode, trial] = exe, size
    for width in (32, 4096):
        times = {key: [] for key in exes}
        for r in range(15):
            results = set()
            for key in rng.sample(list(exes), len(exes)):
                exe, size = exes[key]
                ns, value = map(int, sp.check_output([exe, str(width), str(617+r)]).split())
                times[key].append(ns/1e6)
                results.add(value)
                rows.writerow([*key, width, r, ns, value, size])
            if len(results) != 1:
                raise ValueError(results)
        for key in times:
            print(width, *key, round(statistics.median(times[key]), 3), exes[key][1])
