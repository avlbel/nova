"""Cross-check queue.cpp, queue.rs and queue.goose against the independent model."""
from itertools import product
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from compare import cases, queue_model

DRIVER = r"""
#include <stdint.h>
#include <stdio.h>
_Static_assert(sizeof(size_t) == 8, "LP64");
#ifdef GOOSE
#include "queue.h"
_Static_assert(sizeof(Job_g) == 20 && sizeof(Ticket_g) == 8, "queue layout");
#else
extern size_t queue(size_t, size_t, size_t);
#endif
int main(int argc, char **argv) {
#ifdef GOOSE
    goose_init(argc, argv);
#endif
    size_t n, r, w;
    while (scanf("%zu%zu%zu", &n, &r, &w) == 3)
        printf("%zu\n", (size_t)queue(n, r, w));
#ifdef GOOSE
    goose_exit();
#endif
    return !feof(stdin);
}
"""


def build(d, cc, mode, check):
    lib = d / "queue.o"
    exe = d / "test"
    flags = ["-O3", "-march=native"]
    links = []
    if mode == "rust":
        lib = d / "libqueue.a"
        opts = ["-Cdebug-assertions=yes", "-Coverflow-checks=yes"] if check else []
        sp.run(["rustc", "--edition=2021", "--crate-type=staticlib", "-Copt-level=3",
                "-Ctarget-cpu=native", *opts, HERE / "queue.rs", "-o", lib], check=True)
    else:
        if check:
            flags += ["-fsanitize=address,undefined", "-fno-sanitize-recover=all"]
            links.append("-no-pie")
            if cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
                flags.append("-resource-dir=" + os.environ["CLANG_SAN_RESOURCE"])
        if mode == "cpp":
            cxx = "g++" if cc == "gcc" else "clang++"
            sp.run([cxx, "-std=c++17", *flags, "-c", HERE / "queue.cpp", "-o", lib], check=True)
            links.append("-lstdc++")
        else:
            sp.run([cc, *flags, "-c", d / "queue.c", "-o", lib], check=True)
            flags.append("-DGOOSE")
    sp.run([cc, "-std=c11", *flags, d / "driver.c", lib, *links, "-lm", "-ldl",
            "-pthread", "-o", exe], check=True)
    if mode != "rust" and check:
        symbols = sp.check_output(["nm", lib])
        if not (b"__asan_report" in symbols and b"__ubsan_handle" in symbols):
            raise RuntimeError(f"No sanitizer hooks in {mode} object")
    return exe


def main(d):
    (d / "driver.c").write_text(DRIVER)
    sp.run(["goose", "--standalone", "--header", d / "queue.h",
            "-o", d / "queue.c", HERE / "queue.goose"], check=True)
    tests = cases("queue")
    grid = product((0, 1, 8, 128, 4096, 65536), (42,), (2, 7, 128, 130, 1021))
    tests += [(args, queue_model(*args)) for args in [*grid, (0, 42, 0)]]
    inputs = "".join(f"{n} {r} {w}\n" for (n, r, w), _ in tests)
    expected = "".join(f"{v}\n" for _, v in tests)
    options = [*product(("gcc", "clang"), ("cpp", "goose")), ("gcc", "rust")]
    for (cc, mode), check in product(options, (False, True)):
        cmd = build(d, cc, mode, check)
        p = sp.run([cmd], input=inputs, text=True, capture_output=True,
                   env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"))
        if p.returncode or p.stderr or p.stdout != expected:
            raise RuntimeError((mode, cc, check, p.returncode, p.stderr, p.stdout[-100:]))
        print(cc, mode, "checked" if check else "release", len(tests), flush=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        main(Path(work))
