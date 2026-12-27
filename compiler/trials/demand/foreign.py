"""Additional native mappings for pick C and weave B, one C call per array."""

from hashlib import sha256
import os
import subprocess as sp
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from trials.pick import oracle as pick
from trials.repair.native import FLAGS, HERE
from trials.weave import oracle as weave

ZIG = {"safe": "ReleaseSafe", "fast": "ReleaseFast"}
# ReleaseSafe on W needs __zig_probe_stack when linked by cc.
ZIG_FLAGS = ["-fPIC", "-fstrip", "-fllvm", "-fcompiler-rt"]
BLOOD_FLAGS = ["--release", "--emit", "staticlib", "--emit-header", "out.h", "-o", "work.a"]
MODES = (*ZIG, "blood")
PACKAGE = b"""Package {
    name: "classes"
    version: "0.1.0"
    ffi: Ffi { symbols: ["apply"] }
}
"""
PICK_ZIG = """    if (x == 0) return 0;
    if (x == KEY1) return VAL1 / WIDTH;
    if (x == KEY2) return VAL2 / WIDTH;
    return (x % 97 + 1) / WIDTH;"""
PICK_BLOOD = """    if x == 0 { return 0 }
    if x == KEY1 { return VAL1 / WIDTH }
    if x == KEY2 { return VAL2 / WIDTH }
    (x % 97 + 1) / WIDTH"""


def source(m, mode):
    if m not in ("P", "W") or mode not in MODES:
        raise ValueError((m, mode))
    if mode in ZIG:
        body = pick.manual("C", PICK_ZIG) if m == "P" else weave.manual("B", "    return FORMULA;")
        return "fn level(x: usize) usize {\n" + body + """
}

export fn batch(n: usize, a: [*]const usize, out: [*]usize) void {
    for (0..n) |i| out[i] = level(a[i]);
}
"""
    body = pick.manual("C", PICK_BLOOD) if m == "P" else weave.manual("B", "    FORMULA")
    return """namespace classes

fn level(x: u64) -> u64 {
""" + body + """
}

@export("apply")
pub fn apply(a: [u64], mut out: [u64]) -> u64 {
    let i = 0u64
    while i < a.len() {
        out[i] = level(a[i])
        i += 1
    }
    i
}
"""


def driver(mode):
    if mode not in MODES:
        raise ValueError(mode)
    text = (HERE / "driver.c").read_bytes()
    if mode in ZIG:
        return text
    for old, new in (
        (b"void batch(size_t n, size_t *a, size_t *out);", b"""#include "out.h"
static inline void batch(size_t n, size_t *a, size_t *out) {
    uint64_t count = apply(a, n, out, n);
    if (blood_last_trap_code() || count != n) abort();
}"""),
        (b"    batch(n,a,out);", b"    if (blood_thread_enter()) abort();\n    batch(n,a,out);"),
        (b"    free(a);", b"    blood_thread_leave();\n    free(a);"),
    ):
        if text.count(old) != 1:
            raise ValueError("unexpected repair driver")
        text = text.replace(old, new)
    return text


def build(folder, m, mode):
    folder.mkdir()

    def run(*cmd, cwd=folder, env=None):
        sp.run(cmd, check=True, cwd=cwd, timeout=180, env=env, stdout=sp.DEVNULL)

    start = perf_counter_ns()
    text = source(m, mode)
    host = driver(mode)
    (folder / "driver.c").write_bytes(host)
    if mode in ZIG:
        (folder / "work.zig").write_text(text)
        run("zig", "build-obj", "work.zig", "-O", ZIG[mode], *ZIG_FLAGS, "-femit-bin=work.o")
        args = ["work.o"]
    else:
        # Blood requires its cache to be outside the package checkout.
        package = folder / "classes"
        run("git", "init", "-q", "classes")
        (package / "package.blood").write_bytes(PACKAGE)
        (package / "lib.blood").write_text(text)
        with TemporaryDirectory(dir=folder.resolve()) as cache:
            run("blood", "build", "classes", *BLOOD_FLAGS, cwd=package,
                env=dict(os.environ, BLOOD_CACHE_DIR=cache))
        args = ["-Iclasses", "classes/work.a"]
    run("cc", *FLAGS, "-std=c11", "driver.c", *args, "-lm", "-ldl", "-pthread", "-o", "app")
    elapsed = perf_counter_ns() - start
    exe = folder / "app"
    return dict(name=folder.name, module=m, mode=mode, ns=elapsed, size=exe.stat().st_size,
                source=sha256(text.encode()).hexdigest(), driver=sha256(host).hexdigest(),
                binary=sha256(exe.read_bytes()).hexdigest())
