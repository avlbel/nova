"""Measure Store coverage and cost outside the queues, without editing the compiler."""
import csv
import ctypes
import json
from pathlib import Path
import random
import shutil
import statistics
import subprocess as sp
import sys
import tempfile

from oracle import model

HERE = Path(__file__).resolve().parent
CC = ["cc", "-std=c11", "-O3", "-march=native"]
TYPES = {"tree": "Branch", "world": "Actor", "cache": "Entry"}
DRIVER = r"""
#include <time.h>
#include <unistd.h>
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
    size_t hash = fn_run(EVENTS, seed, width);
    long long elapsed = now() - t;
    NStack stack = lanes_STORENAME[0];
    size_t cell = sizeof(Slot_STORENAME);
    size_t page = sysconf(_SC_PAGESIZE);
    size_t bytes = stack.capacity * cell;
    unsigned char *p = calloc((bytes + page - 1)/page, 1);
    check(p && !mincore(stack.data, bytes, p), "mincore", "probe");
    size_t resident = 0;
    for (size_t j=0; j<bytes; j+=page) resident += (p[j/page] & 1)*page;
    free(p);
    printf("%lld %zu %zu %zu\n", elapsed, hash, cell, resident);
}
"""


def compilers(d):
    temp = d / "compiler"
    temp.mkdir()
    for f in ("nova01.py", "compact01.py", "memory01.py", "syntax01.py",
              "ranges01.py", "runtime01.h"):
        shutil.copy(HERE.parent / f, temp)
    for mode in ("base", "auto", "fields", "adjacent"):
        if mode in ("fields", "adjacent"):
            sp.run(["patch", "-s", "-p0", "-i", HERE / (mode + ".patch")],
                   cwd=temp, check=True)
        for kind in TYPES:
            if kind == "tree" and mode in ("fields", "adjacent"):
                continue
            cmd = [sys.executable, temp / "nova01.py", "--library", "--opt-ranges",
                   HERE / (kind + ".nova")]
            if mode == "base":
                cmd.append("--no-compact")
            info = json.loads(sp.check_output(cmd + ["--inspect"]))["run"]
            code = sp.check_output(cmd + ["--emit-c"], text=True)
            yield kind, mode, "compact_store" in info, code


def cases(kind):
    rng = random.Random(702)
    args = [(n, s, w) for n in range(65) for w in (1, 2, 3, 8, 31)
            for s in (0, 7, 191, 2147483646)]
    args += [(rng.randrange(5000), rng.randrange(2147483647),
              rng.choice([1, 2, 7, 33, 255, 4096])) for _ in range(400)]
    args.append((5000000, 1741, 7))
    return [(a, model(kind, *a)) for a in args]


def prepare(d, long):
    refs = {k: cases(k) for k in TYPES}
    apps = {k: {} for k in TYPES}
    base = {}
    for kind, mode, local, code in compilers(d):
        if mode == "base":
            base[kind] = code
        if mode == "auto" and not local and code != base[kind]:
            raise ValueError("unexpected fallback change")
        if mode in ("fields", "adjacent") and not local:
            raise ValueError("prototype failed to specialize")
        exe = d / (kind + "-" + mode)
        so = exe.with_suffix(".so")
        sp.run(CC + ["-shared", "-fPIC", "-x", "c", "-", "-o", so],
               input=code, text=True, check=True)
        fn = ctypes.CDLL(str(so)).fn_run
        fn.argtypes = [ctypes.c_size_t] * 3
        fn.restype = ctypes.c_size_t
        for args, expected in refs[kind]:
            if fn(*args) != expected:
                raise ValueError((kind, mode, args))
        store = ("Local_" if local else "") + "Store_0_" + TYPES[kind]
        sp.run(CC + ["-x", "c", "-", "-o", exe], text=True, check=True,
               input=code + DRIVER.replace("STORENAME", store).replace(
                   "EVENTS", "2000000" if long else "500000"))
        apps[kind][mode] = (exe, local)
        print(kind, mode, local, "passed", file=sys.stderr, flush=True)
    return apps


def run(d, long):
    apps = prepare(d, long)
    rng = random.Random(2719 if long else 9417)
    out = csv.writer(sys.stdout, lineterminator="\n")
    out.writerow("kind width round mode compact ns hash cell resident".split())
    for width in ((16384,) if long else (32, 4096, 16384)):
        times = {}
        for r in range(21):
            for kind in rng.sample(list(apps), len(apps)):
                results = set()
                for mode in rng.sample(list(apps[kind]), len(apps[kind])):
                    exe, local = apps[kind][mode]
                    ns, h, cell, mem = map(int, sp.check_output(
                        [exe, str(width), str((9123 if long else 617) + r)]).split())
                    times[kind, mode, r] = ns
                    results.add(h)
                    out.writerow([kind, width, r, mode, int(local), ns, h, cell, mem])
                if len(results) != 1:
                    raise ValueError((kind, width, r))
        sys.stdout.flush()
        for kind, variants in apps.items():
            for mode in variants:
                ns = [times[kind, mode, r] for r in range(21)]
                ratios = [v / times[kind, "base", r] for r, v in enumerate(ns)]
                print(width, kind, mode, round(statistics.median(ns)/1e6, 3),
                      round(100*(statistics.median(ratios)-1), 2),
                      sum(x < 1 for x in ratios), file=sys.stderr, flush=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp), sys.argv[1:] == ["--long"])
