"""Cross-check every output against the ordered recurrence. No timing."""
import argparse
from array import array
from itertools import product, repeat
import os
from pathlib import Path
from random import Random
import struct
import subprocess as sp
from tempfile import TemporaryDirectory, TemporaryFile

import foreign

DRIVER = r"""
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#ifdef GOOSE
#include "go.h"
#endif
#ifdef BLOOD
#include "out.h"
#endif

extern void solve(const void *, size_t, int64_t *);

int main(int argc, char **argv) {
#ifdef GOOSE
    goose_init(argc, argv);
#endif
#ifdef BLOOD
    if (blood_thread_enter()) abort();
#endif
    const int64_t guard = INT64_C(0x55aaffcc33006699);
    uint64_t cases = 0;
    for (;;) {
        uint64_t n;
        if (fread(&n, 8, 1, stdin) != 1) abort();
        if (n == UINT64_MAX) break;
        if (n > 131072) abort();
        const size_t bytes = n * WIDTH * sizeof(int32_t);
        const size_t size = bytes ? bytes : sizeof(int32_t);
        int32_t *input = malloc(size), *copy = malloc(size);
        if (!input || !copy) abort();
        int64_t expected[5], out[7];
        input[0] = INT32_MIN;
        if (fread(input, 1, bytes, stdin) != bytes ||
            fread(expected, sizeof expected, 1, stdin) != 1) abort();
        memcpy(copy, input, size);
        for (size_t j = 0; j < 7; ++j) out[j] = guard;
        solve(input, n, out + 1);
        ++cases;
        if (memcmp(input, copy, size) || out[0] != guard || out[6] != guard) {
            fprintf(stderr, "case %" PRIu64 " changed input or guard\n", cases);
            return 2;
        }
        for (size_t j = 0; j < 5; ++j) {
            if (out[j+1] != expected[j]) {
                fprintf(stderr, "case %" PRIu64 ", n=%" PRIu64 ", out[%zu]=%" PRId64
                        ", expected %" PRId64 "\n", cases, n, j, out[j+1], expected[j]);
                return 3;
            }
        }
        free(input);
        free(copy);
    }
    if (fgetc(stdin) != EOF || ferror(stdin)) abort();
#ifdef BLOOD
    blood_thread_leave();
#endif
#ifdef GOOSE
    goose_exit();
#endif
    return fwrite(&cases, 8, 1, stdout) != 1;
}
"""

MIN, MAX = -(1 << 31), (1 << 31) - 1
LIMIT = 131072


def split(x, base):
    q, d = divmod(abs(x), base)
    return (-q, -d) if x < 0 else (q, d)


def add(hi, lo, x, base):
    part, rem = split(x, base)
    hi += part
    lo += rem
    assert MIN <= hi <= MAX and MIN <= lo <= MAX
    carry, lo = split(lo, base)
    hi += carry
    assert MIN <= hi <= MAX
    return hi, lo


def pack(task, rows, data):
    """Write all words, evaluating each previous row when its successor appears."""
    prev = None
    count = hi = lo = hi2 = lo2 = 0
    words = array("i")
    for row in rows:
        words.extend(row)
        if prev is not None:
            if task == "S" and prev[0] != row[0]:
                count += 1
                hi, lo = add(hi, lo, prev[1], 1 << 19)
            if task == "T" and prev[1] < row[0]:
                count += 1
                hi, lo = add(hi, lo, prev[2], 1 << 18)
                hi2, lo2 = add(hi2, lo2, prev[3], 1 << 19)
        prev = row
    width = 2 if task == "S" else 4
    n, tail = divmod(len(words), width)
    assert words.itemsize == 4 and not tail and n <= LIMIT
    data.write(struct.pack("=Q", n))
    words.tofile(data)
    data.write(struct.pack("=5q", count, hi, lo, hi2, lo2))


def edges(base):
    return [MIN, MIN+1, -base-1, -base, 1-base, -1, 0, 1, base-1, base, base+1, MAX-1, MAX]


def dense(task, values):
    for i, (x, y) in enumerate(values):
        yield (i, x) if task == "S" else (1, 0, x, y)
    yield (MIN, MAX) if task == "S" else (1, MAX, MAX, MIN)


def examples(task):
    yield []
    # All selected. Permute the two columns independently of their radices.
    first, second = edges(1 << (19 if task == "S" else 18)), edges(1 << 19)
    values = [(x, second[(5*i+2) % 13]) for i, x in enumerate(first)]
    for length in range(4):
        for xs in product(values, repeat=length):
            yield dense(task, xs)

    # Exhaust adjacent decisions with skipped rows between carries.
    if task == "S":
        for shifts in product((MIN, MAX), repeat=6):
            yield zip(shifts, (524287, 2, -3, -524287, -1, MAX))
    else:
        for starts in product((-1, 0, 1), repeat=5):
            yield zip((MIN, *starts), repeat(0),
                      (262143, 2, -3, -262143, -1, MAX), (-524287, -4, 6, 524287, 2, MIN))

    rng = Random(201754)
    for n in (1, 2, 3, 7, 8, 15, 16, 17, 31, 32, 33, 63, 64, 65, 257, 1023, 1024, 1025, 8191):
        for domain in ((MIN, MAX), (0, 1, 2, -1), None):
            def word():
                return rng.choice(domain) if domain else rng.randint(MIN, MAX)
            yield (tuple(word() for _ in range(2 if task == "S" else 4)) for _ in range(n))

    # Full size. Extremal sums, long walks in both directions and only the first pair selected.
    for values in ((MIN, MAX), (MAX, MIN), (1, -1), (-1, 1)):
        yield dense(task, repeat(values, LIMIT-1))
    if task == "S":
        yield ((i == 0, -1) for i in range(LIMIT))
    else:
        yield ((i == 1, 0, -1, 1) for i in range(LIMIT))
        yield dense(task, ((1, 524287 if i == LIMIT-2 else 0) for i in range(LIMIT-1)))


def reverse_check():
    """For small radices exhaust the signed residues, including exact threshold hits."""
    cases = 0
    for base in range(2, 7):
        for xs in product(range(1-base, base), repeat=4):
            hi = lo = 0
            for x in xs:
                hi, lo = add(hi, lo, x, base)
            total = sum(xs)
            v = r = total % base
            for d in reversed(xs):
                if not 0 < v < base:
                    break
                v -= d
            assert v <= 0 or v >= base
            got = r if v <= 0 else r-base
            assert lo == got and total == hi*base+got
            cases += 1
    print("signed residue sequences", cases, flush=True)


def check(task, mode, san, inputs, count):
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        flags = ["-O3", "-march=native"]
        if san:
            flags += ["-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-no-pie"]
        objects = foreign.build(folder, task, mode, flags, san)
        (folder / "driver.c").write_text(DRIVER)
        defines = ["-D"+mode.upper(), "-DWIDTH="+("2" if task == "S" else "4")]
        sp.run(["gcc", *flags, "-std=c11", *defines, "driver.c", *objects, "-o", "app"],
               cwd=folder, check=True)
        inputs.seek(0)
        run = sp.run(["./app"], cwd=folder, stdin=inputs, capture_output=True, timeout=60,
                     env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"))
        if run.returncode or run.stderr or run.stdout != struct.pack("=Q", count):
            raise RuntimeError((task, mode, san, run.returncode, run.stderr[:2000], run.stdout[:80]))
        print(task, mode, "san" if san else "release", count, "calls", flush=True)


def main():
    if not __debug__:
        raise SystemExit("keep assertions")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--modes", choices=foreign.MODES, nargs="+", default=foreign.MODES)
    opts = parser.parse_args()
    reverse_check()
    for task in "ST":
        with TemporaryFile() as data:
            for count, rows in enumerate(examples(task), 1):
                pack(task, rows, data)
            data.write(struct.pack("=Q", 2**64-1))
            for mode in opts.modes:
                check(task, mode, False, data, count)
                if mode in foreign.SANITIZABLE:
                    check(task, mode, True, data, count)


if __name__ == "__main__":
    main()
