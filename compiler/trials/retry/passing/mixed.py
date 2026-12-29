"""Cross-unit C ABI and mixed scalar/full snapshots on Linux x86-64."""
import os
from pathlib import Path
import resource
import signal
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

from check_passing import LEVELS, choose, compile_nova
from forge import CHECK_ENV, FAST, SAN

MAX = 2**64 - 1
LOW, HIGH = -(2**31), 2**31 - 1
EXPORTS = {"fn_toggle", "fn_pack", "fn_checkrow", "fn_step", "fn_run"}

# The caller is compiled separately, with the original declarations by value.
DRIVER = r"""
#include <stdbool.h>
#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>
typedef struct { size_t f_a, f_b, f_c; int32_t f_m; bool f_e; } S_R;
extern S_R fn_run(size_t, size_t, size_t, size_t, int32_t, bool, size_t, size_t);
extern S_R fn_pack(S_R, size_t, size_t, int32_t, bool);
extern S_R fn_toggle(S_R, size_t);
extern S_R fn_step(S_R, size_t, size_t);
extern size_t fn_checkrow(S_R, size_t);
#define A(i) strtoul(argv[i], 0, 10)
int main(int argc, char **argv) {
    if (argc != 9) return 1;
    S_R s = {7, 2, 3, -4, true};
    if (fn_pack(s, 1, 1, -7, false).f_m != -7 || fn_toggle(s, 2).f_m != 4 ||
        fn_step(s, 2, 0).f_e || fn_checkrow(s, 0) != 3) return 2;
    S_R r = fn_run(A(1), A(2), A(3), A(4), strtol(argv[5], 0, 10), A(6), A(7), A(8));
    printf("%zu %zu %zu %d %d\n", r.f_a, r.f_b, r.f_c, r.f_m, r.f_e);
    return 0;
}
"""


def trap(site, message):
    return -signal.SIGABRT, b"", f"{site}: Nova trap: {message}\n".encode()


def oracle(n, a, b, c, m, e, d, k):
    """Use the final fields of each arm and the checks that must precede them."""
    for _ in range(n):
        if b == MAX:
            return trap("31:11", "overflow")
        b += 1
        if not d:
            return trap("10:11", "zero divisor")
        if m == LOW:
            return trap("13:11", "overflow")
        if c == MAX:
            return trap("14:11", "overflow")
        if k == 1:
            # First pack restores the old sign and flag. Only true runs toggle twice.
            if e and c == 0:
                return trap("11:11", "overflow")
            if e and c == MAX - 1:
                return trap("14:11", "overflow")
            a, b, c = b, c, c + 1 + e
        else:
            # Two nested copies. The observer sees the original flag, then c is read.
            if not (e or k):
                return trap("26:15", "zero divisor")
            if not c:
                return trap("44:14", "zero divisor")
            if m == HIGH:
                return trap("44:25", "overflow")
            a, b, c, m, e = c, b // c, c + 1, m + 1, 1 - e
        if e:
            a = b
    return 0, f"{a} {b} {c} {m} {e}\n".encode(), b""


def cases():
    rows = (
        (0, 0, 0, 0, 0), (1, 3, 2, 1, 2), (4, 3, 2, -1, 2),
        (1, 2, 0, HIGH, 0), (1, 2, 0, HIGH, 1), (1, 2, 1, HIGH, 1),
        (1, MAX, MAX, LOW, 0), (1, 1, MAX, LOW, 1), (1, 1, MAX, 0, 1),
        (2, 0, MAX - 1, 0, 1), (2, 0, MAX - 1, LOW, 1),
    )
    for k in (0, 1, 2):
        for e in (0, 1):
            for n, b, c, m, d in rows:
                yield n, 7, b, c, m, e, d, k


def trials():
    compiler, stock = compile_nova(Path(__file__).with_suffix(".nova").read_text())
    yield "stock", stock
    for name, level in LEVELS.items():
        code, plan = choose(compiler, stock, "run", levels=level)
        stats = plan["run"]["step"]
        assert (stats["definitions"], stats["fields"], stats["copies"]) == (4, 12, 3)
        assert "S_R copy3=*&copy2;" in code
        yield name, code


def check(root, cc, sanitize, code, tests):
    (root / "solution.c").write_text(code)
    flags = list(SAN if sanitize else FAST)
    if sanitize and cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
        flags += ["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]]
    sp.run([cc, "-std=c11", *flags, "-c", "solution.c", "driver.c"], cwd=root, check=True)
    symbols = sp.check_output(["nm", "-g", "--defined-only", "solution.o"], cwd=root, text=True)
    assert {s.split()[-1] for s in symbols.splitlines() if " T " in s} == EXPORTS
    if sanitize:
        flags.append("-no-pie")
        syms = sp.check_output(["nm", "-u", "solution.o"], cwd=root)
        assert b"__asan_report_" in syms and b"__ubsan_handle_" in syms, syms
    sp.run([cc, *flags, "driver.o", "solution.o", "-o", "run"], cwd=root, check=True)
    for args, expected in tests.items():
        p = sp.run(["./run", *map(str, args)], cwd=root, env=CHECK_ENV,
                   capture_output=True, timeout=10)
        actual = p.returncode, p.stdout, p.stderr
        assert actual == expected, (cc, sanitize, args, expected, actual)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    compilers = sys.argv[1:] or ["gcc", "clang"]
    if not set(compilers) <= {"gcc", "clang"}:
        raise SystemExit("usage: mixed.py [gcc] [clang]")
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    tests = {args: oracle(*args) for args in cases()}
    stops = [v[2] for v in tests.values() if v[0]]
    assert len(tests) == 66 and len(set(stops)) == 8
    with TemporaryDirectory() as work:
        root = Path(work)
        (root / "driver.c").write_text(DRIVER)
        for name, code in trials():
            for cc in compilers:
                for sanitize in (False, True):
                    check(root, cc, sanitize, code, tests)
                    print(name, cc, "ASan+UBSan" if sanitize else "O3",
                          len(tests), "cases", len(stops), "traps")
