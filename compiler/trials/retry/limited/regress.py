"""Execute the synthetic transition at each exact budget and one line below it."""
import os
from pathlib import Path
import resource
import signal
import subprocess as sp
from tempfile import TemporaryDirectory

from check_limited import PROGRAM, audit, compile_nova
from limited import LEVELS, choose, targeted
from forge import CHECK_ENV, FAST, SAN

MAIN = r"""
int main(int argc, char **argv) {
    if (argc != 4) return 2;
    printf("%zu\n", fn_run(strtoul(argv[1],0,10),strtoul(argv[2],0,10),strtoul(argv[3],0,10)));
    return 0;
}
"""
DIV = (-signal.SIGABRT, b"", b"8:11: Nova trap: zero divisor\n")
SUB = (-signal.SIGABRT, b"", b"13:11: Nova trap: overflow\n")
CASES = {(0, 0, 6): (0, b"70\n", b""), (1, 2, 5): (0, b"9\n", b""),
         (1, 0, 6): DIV, (1, 1, 6): SUB, (2, 2, 5): SUB}


def variants():
    c, stock = compile_nova(PROGRAM)
    yield "stock", "-", stock
    for name, expected, (_, _, cost, depth) in audit(c, stock, "run", "step"):
        select = targeted if name == "targeted" else choose
        opts = {} if name == "targeted" else {"levels": LEVELS[name]}
        for budget in (cost, cost - 1):
            code, plan = select(c, stock, "run", budget=budget, **opts)
            if budget == cost:
                assert code == expected and plan == {"run": {"step": (cost, depth)}}
            else:
                assert code == stock and not plan
            yield name, budget, code


def check(root, cc, sanitize, code):
    (root / "test.c").write_text(code + MAIN)
    if sanitize:
        flags = list(SAN)
        if cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
            flags += ["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]]
        sp.run([cc, "-std=c11", *flags, "-c", "test.c"], cwd=root, check=True)
        syms = sp.check_output(["nm", "-u", "test.o"], cwd=root)
        assert b"__asan_report_" in syms and b"__ubsan_handle_" in syms, syms
        sp.run([cc, *flags, "-no-pie", "test.o", "-o", "run"], cwd=root, check=True)
    else:
        sp.run([cc, "-std=c11", *FAST, "test.c", "-o", "run"], cwd=root, check=True)
    for args, expected in CASES.items():
        p = sp.run(["./run", *map(str, args)], cwd=root, env=CHECK_ENV, capture_output=True)
        actual = p.returncode, p.stdout, p.stderr
        assert actual == expected, (cc, sanitize, args, expected, actual)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    with TemporaryDirectory() as work:
        for name, budget, code in variants():
            for cc in ("gcc", "clang"):
                for sanitize in (False, True):
                    check(Path(work), cc, sanitize, code)
            print(name, budget, "inline" if "nv_transfer_" in code else "stock",
                  "gcc clang O3 ASan+UBSan", len(CASES), "cases")
