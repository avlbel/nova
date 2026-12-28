"""Small cross-language checks before pricing a bundle. No measurements."""
from array import array
import itertools
import os
from pathlib import Path
from random import Random
import subprocess as sp
from tempfile import TemporaryDirectory

import foreign

DRIVER = r"""
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#ifdef GOOSE
#include "go.h"
#endif
#ifdef BLOOD
#include "out.h"
#endif
%s
typedef size_t (*Apply)(size_t *, size_t *, size_t, size_t, size_t);
static Apply functions[8] = {apply0, apply1, apply2, apply3, apply4, apply5, apply6, apply7};
int main(int argc, char **argv) {
#ifdef GOOSE
    goose_init(argc, argv);
#endif
#ifdef BLOOD
    if (blood_thread_enter()) abort();
#endif
    size_t hdr[3], input[4098], orig[4098], out[4098];
    while (fread(hdr, 8, 3, stdin) == 3) {
        size_t n = hdr[0], m = hdr[1], limit = hdr[2];
        if (n > 4096 || m > 4096) abort();
        input[0] = 123;
        input[n+1] = 456;
        if (fread(input+1, 8, n, stdin) != n) abort();
        memcpy(orig, input, 8*(n+2));
        for (size_t i = 0; i < 8; ++i) {
            memset(out, 0xa5, 8*(m+2));
            size_t r = functions[i](input+1, out+1, n, m, limit);
            if (memcmp(input, orig, 8*(n+2)) ||
                out[0] != UINT64_C(0xa5a5a5a5a5a5a5a5) || out[m+1] != out[0]) abort();
            if (fwrite(&r, 8, 1, stdout) != 1 || fwrite(out+1, 8, m, stdout) != m) abort();
        }
    }
#ifdef BLOOD
    blood_thread_leave();
#endif
#ifdef GOOSE
    goose_exit();
#endif
    return 0;
}
""" % "\n".join(f"extern size_t apply{i}(size_t *, size_t *, size_t, size_t, size_t);" for i in range(8))


def examples():
    values = [0, 1, 2, 2**64-1]
    for n in range(4):
        for xs in itertools.product(values, repeat=n):
            for m, k in itertools.product(range(5), values):
                yield xs, m, k
    rng = Random(201720)
    for n in (1, 2, 3, 7, 31, 32, 63, 64, 65, 257, 4096):
        xs = [rng.getrandbits(64) for _ in range(n)]
        for m in sorted({0, n-1, n, min(4096, 2*n)}):
            for k in (0, 1, 2**32-1, 2**63, 2**64-1, xs[n//2]):
                yield xs, m, k


def model(task, xs, m, k):
    n = min(len(xs), m)
    ys = [[] for _ in range(8)]
    last = [-1]*8
    for j, x in enumerate(xs[:n]):
        p = xs[j-1] if j else x
        decision = (p<k<=x, p>=k>x, p<=k<x, p>k>=x, p!=x==k, p==k!=x, p<x and x>=k, p>x and x<=k)
        fails = (x<k, x>=k, x<=k, x>k, x!=k, x==k, x==0 or x>=k, 0<x<k)
        for i in range(8):
            if fails[i]:
                last[i] = j
            v = (j+1 if j and decision[i] else 0) if task == "E" else j-last[i]
            ys[i].append(v)
    for y in ys:
        yield n
        yield from y
        yield from [0xa5a5a5a5a5a5a5a5]*(m-n)


def check(task, mode, san, inputs, expected):
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        flags = ["-O3", "-march=native"]
        if san:
            flags += ["-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-no-pie"]
        objects = foreign.build(folder, task, mode, flags, san)
        (folder/"driver.c").write_text(DRIVER)
        sp.run(["gcc", *flags, "-std=c11", "-I.", "-D"+mode.upper(), "driver.c", *objects, "-o", "app"],
               cwd=folder, check=True)
        p = sp.run(["./app"], cwd=folder, input=inputs, capture_output=True, timeout=60,
                   env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"))
        assert p.returncode == 0 and not p.stderr and p.stdout == expected, (
            task, mode, san, p.returncode, p.stderr[:300], len(p.stdout), len(expected))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    for task in "ER":
        inputs, expected = array("Q"), array("Q")
        for count, (xs, m, k) in enumerate(examples(), 1):
            inputs.extend([len(xs), m, k, *xs])
            expected.extend(model(task, xs, m, k))
        for mode in foreign.MODES:
            for san in ((False, True) if mode in ("c", "cpp", "goose") else (False,)):
                check(task, mode, san, inputs.tobytes(), expected.tobytes())
                print(task, mode, "san" if san else "release", count, "cases", count*8, "calls", flush=True)
