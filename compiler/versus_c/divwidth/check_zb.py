"""Cross-check the Zig and Blood kernels and reproduce the Zig aliasing control."""
from itertools import product
import os
from pathlib import Path
from random import Random
import runpy
import subprocess as sp
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
COMPILER = HERE.parents[1]
PACKAGE = """Package {
    name: "rows"
    version: "0.1.0"
    ffi: Ffi { symbols: ["fn_width"] }
}
"""
ZIG_FLAGS = ["-fPIC", "-fstrip", "-fllvm", "-fcompiler-rt"]
BLOOD_FLAGS = ["--release", "--emit", "staticlib", "--emit-header", "out.h", "-o", "librows.a"]
DRIVER = r"""
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#ifdef BLOOD
#include "out.h"
#endif
extern size_t fn_run(size_t, size_t, size_t);

int main(void) {
#ifdef BLOOD
    if (blood_thread_enter()) abort();
    /* Bypass the common bounds only for this direct export check. */
#ifdef QUEUE
    uint64_t bad = fn_width(1, 42, NULL, 0, NULL, 0);
#else
    uint64_t bad = fn_width(1, 42, NULL, 0);
#endif
    int32_t code = blood_last_trap_code();
    const char *why = blood_last_trap_msg();
    if (bad || code != 2 || !why || !strstr(why, "division_by_zero")) abort();
#endif
    size_t n, r, w;
    while (scanf("%zu%zu%zu", &n, &r, &w) == 3)
        printf("%zu\n", fn_run(n, r, w));
#ifdef BLOOD
    blood_thread_leave();
#endif
    return !feof(stdin);
}
"""


def references(task):
    world = runpy.run_path(str(COMPILER / "generalization/oracle.py"))["model"]
    queue = runpy.run_path(str(COMPILER / "queue/oracle.py"))["model"]
    cases = list(product((0, 1, 2, 7, 8, 32, 128), (0, 1, 42, 2147483646),
                         (1, 2, 3, 7, 64, 128, 130, 1021)))
    cases += list(product((4096, 65536), (42,), (2, 7, 128, 130, 1021)))
    cases += list(product((4096, 65536), (2147483646,), (1, 4097, 65537)))
    Random(28017).shuffle(cases)
    return [(args, world(task, *args) if task == "world" else queue(*args)) for args in cases]


def build(folder, task, mode, alias):
    flags = ["-DQUEUE"] if task == "queue" else []
    if mode == "blood":
        sp.run(["git", "init", "-q"], cwd=folder, check=True)
        (folder / "package.blood").write_text(PACKAGE)
        (folder / "lib.blood").write_bytes((HERE / f"{task}.blood").read_bytes())
        for cmd in (["check"], ["test"], ["build", "rows", *BLOOD_FLAGS]):
            with TemporaryDirectory() as cache:
                sp.run(["blood", *cmd], check=True, cwd=folder,
                       env=dict(os.environ, BLOOD_CACHE_DIR=cache))
        return [*flags, "-DBLOOD", "librows.a", "-lm", "-ldl", "-pthread"]
    source = (HERE / f"{task}.zig").read_text()
    if alias:
        temp = "            const guide = ticket(p, b);\n"
        if source.count(temp) != 1 or source.count(".leader = guide,") != 1:
            raise ValueError("review the Zig aliasing control")
        source = source.replace(temp, "").replace(".leader = guide,", ".leader = ticket(p, b),")
    (folder / "work.zig").write_text(source)
    sp.run(["zig", "build-obj", "work.zig", "-O", mode, *ZIG_FLAGS, "-femit-bin=rows.o"],
           cwd=folder, check=True)
    return [*flags, "rows.o"]


def check(task, mode, refs, alias=False):
    data = "".join(f"{n} {r} {w}\n" for (n, r, w), _ in refs)
    expected = "".join(f"{value}\n" for _, value in refs)
    with TemporaryDirectory() as work:
        folder = Path(work) / "rows"
        folder.mkdir()
        flags = build(folder, task, mode, alias)
        (folder / "driver.c").write_text(DRIVER)
        for cc in ("gcc", "clang"):
            sp.run([cc, "-O3", "-march=native", "-std=c11", "-I.", HERE / "zb.c",
                    "driver.c", *flags, "-o", "test"], cwd=folder, check=True)
            out = sp.run(["./test"], cwd=folder, input=data, text=True, capture_output=True)
            if out.returncode or out.stderr or out.stdout != expected:
                raise RuntimeError((task, mode, cc, out.returncode, out.stderr, out.stdout[:100]))
            print(task, mode, cc, "alias" if alias else "ok", len(refs), flush=True)


if __name__ == "__main__":
    for task in ("world", "queue"):
        refs = references(task)
        for mode in ("blood", "ReleaseSafe", "ReleaseFast"):
            check(task, mode, refs)
            if task == "world" and mode != "blood":
                if dict(refs)[2, 0, 1] != 28674:
                    raise RuntimeError("changed reference")
                check(task, mode, [((2, 0, 1), 28677)], alias=True)
