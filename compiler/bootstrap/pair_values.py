"""Independent value and first-trap checks for pair and lines on Linux LP64."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from itertools import product
import os
from pathlib import Path
import resource
import signal
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

import owner_exec as owner


MAX = 2**64 - 1
COMPILER = owner.HERE.parent
DRIVER = rb"""
#include <stdio.h>
#include <stdlib.h>
_Static_assert(sizeof(size_t)==8 && sizeof(unsigned long)==8, "LP64");
int main(int argc, char **argv) {
    if (argc != ARGC) return 80;
    size_t n = strtoul(argv[1], NULL, 10);
    size_t seed = strtoul(argv[2], NULL, 10);
    for (int repeat = 0; repeat < 2; ++repeat) {
        size_t result = CALL;
        printf("%zu\n", result);
        fflush(stdout);
    }
    return 0;
}
"""


def targets():
    work = (COMPILER / "bench01/work.nova").read_bytes()
    assert work.count(b"fn pair(") == 1
    start = work.index(b"fn pair(")
    # Line one of the isolated library is the declaration of pair.
    pair = work[start:work.index(b"\n}\n", start) + 3]
    lines = (COMPILER / "versus_c/study/lines.nova").read_bytes()
    pair_main = DRIVER.replace(b"ARGC", b"3").replace(b"CALL", b"fn_pair(n, seed)")
    lines_main = DRIVER.replace(b"ARGC", b"4").replace(
        b"CALL", b"fn_run(n, seed, strtoul(argv[3], NULL, 10))")
    yield "pair", pair, pair_main, (1, 4, 251), pair_cases, pair_result
    yield "lines", lines, lines_main, (1, 11, 12, 19, 20), lines_cases, lines_result


def success(value):
    return 0, f"{value}\n".encode() * 2, b""


def trap(site, error):
    return -signal.SIGABRT, b"", f"{site}: Nova trap: {error}\n".encode()


def pair_cases(cap):
    yield 0, MAX
    yield 1, 251
    yield cap, 126
    yield cap, MAX - cap + 1
    yield cap + 1, 250
    yield cap + 1, MAX - cap      # Last expression fits, push fails.
    yield cap + 1, MAX - cap + 1  # Same full array, but the expression fails first.
    yield MAX, MAX
    yield MAX, 0


def pair_result(cap, n, seed):
    # The first invalid index for seed+i is MAX-seed+1. Both arrays have
    # the same length at the loop head, and the first push evaluates i+seed.
    limit = MAX - seed + 1
    if n > min(cap, limit):
        if limit <= cap:
            return trap("6:17", "overflow")
        return trap("6:9", "stack capacity")
    # Direct dot product, bounded by cap * 250 * 126.
    return success(sum(((seed + i) % 251) * ((seed + n - 1 - i) % 127)
                       for i in range(n)))


def lines_cases(_cap):
    yield 0, MAX, MAX
    yield 1, 0, 0       # With cap=1, the second end fails before any text overflow.
    yield 1, 1, 0
    yield 1, 25, 1
    yield 1, 26, 2
    yield 1, 1, MAX     # The computed number of characters overflows.
    yield 1, 0, MAX     # Number fits, but the text does not.
    yield 1, MAX, 0     # At cap=1 the second byte overflows before the full push.
    yield 1, MAX, MAX
    yield 3, 25, 0
    yield 3, 27, 1
    yield 2, MAX - 9, 0
    yield 3, MAX - 9, 0  # With cap>=12 only the third iteration overflows.
    yield 2, 2**32 + 3, 1


def lines_result(cap, n, seed, width):
    # No array or reverse walk. Each character has weight j+1 regardless
    # of traversal order. With these capacities score is at most 20*90*8.
    result = 0
    for i in range(n):
        score = used = 0
        for j in range(8):
            base = seed + i + j
            if base > MAX:
                return trap("9:30", "overflow")
            length = width + base % 4
            if length > MAX:
                return trap("9:25", "overflow")
            room = cap - used
            valid = MAX - base + 1
            if length > min(room, valid):
                if valid <= room:  # Evaluate the character before resizing.
                    return trap("12:33", "overflow")
                return trap("12:17", "stack capacity")
            score += (j + 1) * sum(65 + (base + p) % 26 for p in range(length))
            used += length
            if j >= cap:
                return trap("15:13", "stack capacity")
        result = (result * 65537 + score) % 1000000007
    return success(result)


def sources(root, kits, name, text):
    path = root / (name + ".nova")
    path.write_bytes(text)

    def generate(cmd):
        p = sp.run(cmd, input=text, capture_output=True, timeout=30)
        assert p.returncode == 0 and p.stdout and not p.stderr, (name, cmd, p.returncode, p.stderr)
        return p.stdout

    gcc, clang = [generate(["bash", kit / "c11.sh", "--diagnostics=json"]) for kit in kits]
    assert gcc == clang, name
    cmd = [sys.executable, "-BS", COMPILER / "nova01.py", "--library", "--emit-c"]
    units = {"b4": gcc, "python": generate([*cmd, path]), "ir": generate([*cmd, "--opt-ir", path])}
    print("source", name, sha256(text).hexdigest())
    for variant, code in units.items():
        print("unit", name, variant, sha256(code).hexdigest(), flush=True)
    return units


def build(root, code, cc, static, san, cap):
    flags = owner.flags(cc, static, san, cap)
    app = root / "probe"
    if san:
        obj = root / "probe.o"
        compile_flags = [f for f in flags if f != "-no-pie"]
        sp.run([*compile_flags, "-x", "c", "-c", "-", "-o", obj], input=code,
               check=True, timeout=60)
        refs = sp.check_output(["nm", "-u", obj], timeout=10)
        assert b"__asan_report_" in refs and b"__ubsan_handle_" in refs, refs
        sp.run([*flags, obj, "-o", app], check=True, timeout=60)
        owner.marked(app)
    else:
        sp.run([*flags, "-x", "c", "-", "-o", app], input=code, check=True, timeout=60)
    return app


def check(root, kits, name, text, driver, capacities, cases, oracle):
    units = sources(root, kits, name, text)
    env = dict(os.environ, ASAN_OPTIONS="detect_leaks=1:halt_on_error=1",
               UBSAN_OPTIONS="halt_on_error=1")
    builds = runs = traps = 0
    for cap in capacities:
        tests = {args: oracle(cap, *args) for args in cases(cap)}
        counts = Counter(err.decode().strip() or "ok" for _, _, err in tests.values())
        assert counts["ok"] and len(counts) >= 3
        for (variant, unit), cc, static, san in product(units.items(), owner.CC, (0, 1), (0, 1)):
            app = build(root, unit + driver, cc, static, san, cap)
            builds += 1
            for args, expected in tests.items():
                p = sp.run([app, *map(str, args)], capture_output=True, env=env, timeout=10)
                got = p.returncode, p.stdout, p.stderr
                assert got == expected, (name, cap, variant, cc, static, san, args, got, expected)
                runs += 1
                traps += int(bool(p.returncode))
        print("per build", name, cap, dict(sorted(counts.items())), flush=True)
    print("verified", name, builds, "builds", runs, "runs", traps, "traps", flush=True)


if __name__ == "__main__":
    opt = ArgumentParser(description=__doc__)
    opt.add_argument("owner_gcc", type=Path, metavar="OWNER_GCC")
    opt.add_argument("owner_clang", type=Path, metavar="OWNER_CLANG")
    args = opt.parse_args()
    if not __debug__:
        opt.error("keep assertions enabled")
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    kits = args.owner_gcc.resolve(), args.owner_clang.resolve()
    with TemporaryDirectory() as work:
        for target in targets():
            check(Path(work), kits, *target)
