"""Call Nova run with two writable pages. Observe both after an abort."""
import argparse
from array import array
import mmap
import os
from pathlib import Path
import signal
import subprocess as sp
import tempfile

import engine
from check import CASES, MAX, bc, formula, observe

PAGE = mmap.PAGESIZE
SLOTS = PAGE // 8
# Seven pages like pair_guard.c. Both operands can now be modified by run.
PROBE = r"""
#define _DEFAULT_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <sys/mman.h>
#include <unistd.h>
#include "array_abi.h"
typedef Array_0_usize A;
extern size_t fn_run(A *, A *, size_t);

int main(int argc, char **argv) {
    size_t r[5], page = (size_t)sysconf(_SC_PAGESIZE);
    if (argc != 2 || page < 4096 || fread(r, sizeof r, 1, stdin) != 1) return 2;
    unsigned char *p = mmap(NULL, 7*page, PROT_NONE, MAP_SHARED, atoi(argv[1]), 0);
    if (p == MAP_FAILED) return 3;
    for (size_t i = 1; i < 7; i += 2)
        if (mprotect(p+i*page, page, PROT_READ|PROT_WRITE)) return 4;
    NStack *stack = (NStack *)(p+page);
    A *a = (A *)(p+2*page-2*sizeof(A));
    for (size_t i = 0; i < 2; ++i) {
        size_t n = r[1+i], side = r[3+i], slots = page/sizeof(size_t);
        if (n > slots || side > 2 || (side == 2 && n)) return 5;
        size_t *data = (size_t *)(p+(3+2*i)*page);
        if (side == 1) data += slots-n;
        if (side == 2) data = NULL;
        stack[i] = (NStack){data, n, 1, n};
        a[i] = (A){{stack+i, 0, 1}, n, data};
    }
    if (mprotect(p+page, page, PROT_READ)) return 6;
    size_t sum = fn_run(a, a+1, r[0]);
    return fwrite(&sum, sizeof sum, 1, stdout) != 1 || munmap(p, 7*page);
}
"""


def oracle(task, src, dst, reps):
    p = total = 0
    for t in range(reps):
        error = observe(task, src, dst)
        if error:
            return -signal.SIGABRT, error, b""
        if src:
            total += dst[p] + len(src)
            src[p] = dst[p] * 65537 + t
            assert total <= MAX and src[p] <= MAX
            p = (p+1) % len(src)
    return 0, b"", array("Q", [total]).tobytes()


def examples(task):
    yield [], 0, 3
    yield [], 2, 1
    yield [MAX], 0, 0
    yield [1], 0, 1
    yield [1, 2, 3], 5, 5
    yield [2**32-1, 2**32, 2**32+1, MAX], 4, 1
    yield list(range(1, SLOTS+1)), SLOTS, 3
    yield list(range(1, SLOTS+1)), SLOTS-1, 1
    if task in ("before", "overflow", "zero"):
        bad = 0 if task == "zero" else MAX
        for pos in (1, 2, 3):
            xs = [1, 2, 3, 4]
            xs[pos] = bad
            yield xs, 2, 1
        yield [bad], 0, 1
    if task == "zero":
        # charge(97) = 0, so run stores 0 and the second pass traps.
        yield [97, 3], 2, 2


def page(data, side):
    raw = array("Q", data).tobytes()
    return (raw.rjust if side == 1 else raw.ljust)(PAGE, b"\xa5")


def exercise(tmp, exe, task):
    passed = stopped = 0
    with tempfile.TemporaryFile(dir=tmp) as mem:
        mem.truncate(7 * PAGE)
        fd = mem.fileno()
        for xs, n, reps in examples(task):
            ys = [MAX-i for i in range(n)]
            src, dst = xs.copy(), ys.copy()
            expected = oracle(task, src, dst, reps)
            for left in range(2 if xs else 3):
                for right in range(2 if ys else 3):
                    packet = array("Q", [reps, len(xs), n, left, right]).tobytes()
                    key = task, xs[:6], n, reps, left, right
                    for i, data, side in ((3, xs, left), (5, ys, right)):
                        size = os.pwrite(fd, page(data, side), i*PAGE)
                        assert size == PAGE
                    p = sp.run([exe, str(fd)], input=packet, capture_output=True,
                               pass_fds=(fd,), timeout=20,
                               env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"))
                    assert (p.returncode, p.stderr, p.stdout) == expected, (
                        key, expected, p.returncode, p.stderr[:500], p.stdout[:80])
                    for i, data, side in ((3, src, left), (5, dst, right)):
                        assert os.pread(fd, PAGE, i*PAGE) == page(data, side), (key, i)
                    stopped += p.returncode != 0
                    passed += p.returncode == 0
    return passed, stopped


def run(tmp, san, short=False):
    main, unit, exe = tmp/"probe.c", tmp/"unit.c", tmp/"probe"
    main.write_text(PROBE)
    builds = good = bad = 0
    for task, expr in CASES.items():
        text = formula(expr) + engine.RUN
        base, trial = engine.emit(text, "base"), engine.emit(text, "map")
        assert (base == trial) == (task in ("large", "divisor")), task
        variants = {"base": base, "map": trial}
        if short:
            variants = {mode: engine.emit(text, mode) for mode in ("early", "shared")}
        for mode, code in variants.items():
            assert (code == base) == (mode == "base" or task in ("large", "divisor"))
            unit.write_text(code + bc.ASSERTS)
            for cc in ("gcc", "clang"):
                for target in ([], ["-O3", "-march=haswell"]):
                    bc.build_c(cc, "-fPIE", *target, main, unit, "-o", exe, san=san)
                    ok, traps = exercise(tmp, exe, task)
                    builds += 1
                    good += ok
                    bad += traps
                    print(cc, target or ["-O2"], task, mode, ok, traps, flush=True)
    print("sanitize", san, "builds", builds, "successful", good, "expected traps", bad)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--sanitize", action="store_true")
    parser.add_argument("--short", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    with tempfile.TemporaryDirectory() as work:
        run(Path(work), args.sanitize, args.short)
