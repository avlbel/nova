"""Small executable oracle for carry, checked operations and rival trap sites."""
import os
from pathlib import Path
import resource
import signal
import subprocess as sp
from tempfile import TemporaryDirectory

from check_passing import LEVELS, PROGRAM, choose, compile_nova
from forge import CHECK_ENV, FAST, SAN

MAIN = r"""
int main(int argc, char **argv) {
    if (argc != 5) return 2;
    S_Row z = fn_run(strtoul(argv[1],0,10), strtoul(argv[2],0,10),
                     strtoul(argv[3],0,10), strtoul(argv[4],0,10));
    printf("%zu %zu %zu\n", z.f_a, z.f_b, z.f_c);
    return 0;
}
"""


def trap(site, message):
    return -signal.SIGABRT, b"", f"{site}: Nova trap: {message}\n".encode()


def reply(a, b, c):
    return 0, f"{a} {b} {c}\n".encode(), b""


CASES = {
    (0, 0, 2, 0): reply(64, 2, 0),
    (1, 2, 0, 0): reply(32, 1, 66),
    (2, 2, 0, 0): reply(16, 0, 33),
    (1, 2, 1, 3): reply(32, 1, 67),
    (2, 2, 1, 3): reply(16, 0, 99),
    (1, 2, 2, 1): reply(32, 1, 4),
    (2, 2, 2, 1): reply(16, 0, 32),
    (1, 2, 4, 2): reply(32, 1, 66),
    (1, 0, 2, 0): trap("8:11", "zero divisor"),
    (1, 2, 2, 0): trap("28:47", "zero divisor"),
    (1, 0, 1, 2**64 - 1): trap("8:11", "zero divisor"),
    (1, 1, 1, 2**64 - 1): trap("14:11", "overflow"),
    (3, 2, 0, 0): trap("9:11", "overflow"),
}


def trials():
    compiler, stock = compile_nova(PROGRAM)
    yield "stock", stock
    for name, level in LEVELS.items():
        code, plan = choose(compiler, stock, "run", levels=level)
        assert plan["run"]["step"]["copies"] == 1
        yield name, code


def check(root, cc, sanitize, code):
    (root / "test.c").write_text(code + MAIN)
    flags = list(SAN if sanitize else FAST)
    if sanitize and cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
        flags += ["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]]
    sp.run([cc, "-std=c11", *flags, "-c", "test.c"], cwd=root, check=True)
    if sanitize:
        flags.append("-no-pie")
        syms = sp.check_output(["nm", "-u", "test.o"], cwd=root)
        assert b"__asan_report_" in syms and b"__ubsan_handle_" in syms, syms
    sp.run([cc, *flags, "test.o", "-o", "run"], cwd=root, check=True)
    for args, expected in CASES.items():
        p = sp.run(["./run", *map(str, args)], cwd=root, env=CHECK_ENV,
                   capture_output=True, timeout=10)
        actual = p.returncode, p.stdout, p.stderr
        assert actual == expected, (cc, sanitize, args, expected, actual)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    with TemporaryDirectory() as work:
        for name, code in trials():
            for cc in ("gcc", "clang"):
                for sanitize in (False, True):
                    check(Path(work), cc, sanitize, code)
                    print(name, cc, "ASan+UBSan" if sanitize else "O3", len(CASES), "cases")
