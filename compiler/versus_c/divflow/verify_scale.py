"""Cross-check scale.h against independent unsigned divmod. No timing data."""

from argparse import ArgumentParser
from array import array
from collections import Counter
from hashlib import sha256
import os
from pathlib import Path
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

from identity import apply, prepare, vectors64


HERE = Path(__file__).resolve().parent
DRIVER = r"""
#include <stdint.h>
#include <inttypes.h>
#include <stdio.h>
#include "scale.h"
#ifndef FLOW_WIDE
#error This test requires the wide arithmetic path.
#endif
_Static_assert(sizeof(size_t)==8 && sizeof(uint64_t)==8, "LP64 required");

/* Separately exercise the emitted arithmetic on run-time parameters. */
__attribute__((noinline))
int verify_pair(const uint64_t *row, uint64_t d, FlowScale p) {
    if (flow_q(row[0],p)!=row[1]) return 5;
    if (flow_mod(row[0],d,p)!=row[2]) return 6;
    return 0;
}

int main(void) {
    uint64_t header[5], row[3], groups=0, pairs=0;
    size_t read;
    while ((read=fread(header, 1, sizeof header, stdin)) != 0) {
        if (read != sizeof header) return 4;
        uint64_t d=header[0], count=header[1];
        if (!d || !count) return 2;
        FlowScale p=flow_prepare(d);
        if (p.factor!=header[2] || p.bias!=header[3] || p.shift!=header[4]) return 3;
        for (uint64_t i=0; i<count; ++i) {
            if (fread(row, sizeof *row, 3, stdin)!=3) return 4;
            int status=verify_pair(row,d,p);
            if (status) return status;
            ++pairs;
        }
        ++groups;
    }
    if (!feof(stdin) || ferror(stdin)) return 7;
    printf("%" PRIu64 " %" PRIu64 "\n", groups, pairs);
    return 0;
}
"""


def build(root, cc, sanitize):
    flags = ["-std=c11", "-O3", "-march=native"]
    if sanitize:
        flags.extend(["-fsanitize=address,undefined", "-fno-sanitize-recover=all",
                      "-fno-omit-frame-pointer", "-no-pie"])
        if cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
            flags.extend(["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]])
    exe = root / (cc + ("-san" if sanitize else "-opt"))
    sp.run([cc, *flags, "-I", HERE, "-x", "c", "-", "-o", exe],
           input=DRIVER.encode(), check=True, timeout=60)
    # Inspect the test function, not just the set of linked runtime symbols.
    code = b"".join(sp.check_output(["objdump", "-d", "--disassemble="+symbol, exe], timeout=10)
                    for symbol in ("verify_pair", "verify_pair.cold"))
    assert b"<verify_pair>:" in code
    for marker in (b"__asan_report_load", b"__ubsan_handle_shift_out_of_bounds"):
        assert (marker in code) == sanitize, (exe, marker)
    print(exe.name, "instrumentation", sanitize, flush=True)
    return exe


def invoke(exe, raw, expected, code=0):
    p = sp.run([exe], input=raw, capture_output=True, timeout=30)
    assert (p.returncode, p.stdout, p.stderr) == (code, expected, b""), (
        exe, code, p.returncode, p.stdout[:120], p.stderr[:300])


def controls(exe):
    invoke(exe, b"", b"0 0\n")
    x, d = (1 << 64)-3, 7
    row = array("Q", [d, 1, *prepare(d), x, *divmod(x, d)])
    invoke(exe, row.tobytes(), b"1 1\n")
    # Change only a reference field. Zero must be rejected by the harness
    # before the positive-divisor helper; it is not a test of a Nova trap.
    for index, code in ((0, 2), (2, 3), (3, 3), (4, 3), (6, 5), (7, 6)):
        bad = row[:]
        bad[index] = bad[index] ^ 1 if index else 0
        invoke(exe, bad.tobytes(), b"", code)
    invoke(exe, row[:-1].tobytes(), b"", 4)
    invoke(exe, row[:2].tobytes(), b"", 4)


def batches(smoke):
    buf = array("Q")
    assert buf.itemsize == 8 and sys.byteorder == "little"
    groups, pairs = 0, Counter()
    for name, d, xs in vectors64(smoke):
        p = prepare(d)
        buf.extend([d, len(xs), *p])
        for x in xs:
            q, r = divmod(x, d)
            assert apply(x, d, p) == (q, r)
            buf.extend((x, q, r))
        groups += 1
        pairs[name] += len(xs)
        if len(buf) >= 131072:  # roughly 1 MiB, keep input in pipes
            yield buf.tobytes(), groups, pairs
            buf, groups, pairs = array("Q"), 0, Counter()
    if groups:
        yield buf.tobytes(), groups, pairs


def check(root, smoke):
    programs = [build(root, cc, san) for cc in ("gcc", "clang") for san in (False, True)]
    for exe in programs:
        controls(exe)
    groups, pairs, digest = 0, Counter(), sha256()
    for raw, size, counts in batches(smoke):
        expected = f"{size} {sum(counts.values())}\n".encode()
        for exe in programs:
            invoke(exe, raw, expected)
        digest.update(raw)
        groups += size
        pairs.update(counts)
    print("per build", groups, "groups", sum(pairs.values()), "pairs", dict(pairs))
    print("header", sha256((HERE/"scale.h").read_bytes()).hexdigest())
    print("wire", digest.hexdigest())


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    with TemporaryDirectory() as work:
        check(Path(work), args.smoke)
