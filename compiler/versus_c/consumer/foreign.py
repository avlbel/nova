"""One external call per consumer. No edits to compiler-generated code."""
import os
import subprocess as sp
from tempfile import TemporaryDirectory

from avx import body
from kernels import TASKS as SCALAR
from loops import RGB

ZIG = {"safe": "ReleaseSafe", "fast": "ReleaseFast"}
MODES = ("cpp", "rust", "goose", *ZIG, "blood")
FORMULAS = {
    "invoice": SCALAR["invoice"], "branch": SCALAR["branch"], "rgb": RGB,
    "level": body("level"), "hours": body("hours"),
}
RUST_FLAGS = ["--edition=2021", "--crate-type=lib", "--emit=obj", "-Copt-level=3",
              "-Cpanic=abort", "-Ctarget-cpu=haswell"]
ZIG_FLAGS = ["-mcpu=haswell", "-fPIC", "-fstrip", "-fllvm", "-fcompiler-rt"]
BLOOD_FLAGS = ["--release", "--emit", "staticlib", "--emit-header", "out.h", "-o", "work.a"]
PACKAGE = """Package {
    name: "consumer"
    version: "0.1.0"
    ffi: Ffi { symbols: ["consume"] }
}
"""
LIBS = ["-lm", "-ldl", "-pthread"]

CPP = """#include <cstddef>
using std::size_t;
static size_t charge(size_t x) {
BODY
}

static size_t work(const size_t *__restrict a, size_t *__restrict dst, size_t n) {
    for (size_t i = 0; i < n; ++i) dst[i] = charge(a[i]);
    return n;
}

extern "C" size_t fn_run_plain(size_t *__restrict src, size_t *__restrict dst,
                              size_t n, size_t reps) {
    size_t sum = 0, p = 0;
    for (size_t t = 0; t < reps; ++t) {
        const size_t k = work(src, dst, n);
        if (k > 0) {
            const size_t v = dst[p];
            sum += v + k;
            src[p] = v * 65537 + t;
            if (++p == k) p = 0;
        }
    }
    return sum;
}
"""

RUST = """extern "C" { fn abort() -> !; }

fn charge(x: usize) -> usize {
BODY
}

fn work(src: &[usize], dst: &mut [usize]) -> usize {
    for (x, y) in src.iter().zip(dst.iter_mut()) {
        *y = charge(*x);
    }
    src.len()
}

// The driver supplies disjoint, aligned arrays of the same length.
#[no_mangle]
pub unsafe extern "C" fn fn_run_plain(a: *mut usize, b: *mut usize,
                                      n: usize, reps: usize) -> usize {
    let src = std::slice::from_raw_parts_mut(a, n);
    let dst = std::slice::from_raw_parts_mut(b, n);
    let (mut sum, mut p) = (0, 0);
    for t in 0..reps {
        let k = work(src, dst);
        if k > 0 {
            let Some(&v) = dst.get(p) else { abort() };
            sum += v + k;
            let Some(slot) = src.get_mut(p) else { abort() };
            *slot = v * 65537 + t;
            p += 1;
            if p == k { p = 0; }
        }
    }
    sum
}
"""

GOOSE = """fn charge(x: u64) -> u64 {
BODY
}

fn work(src: const u64[:], dst: u64[:]) -> i64 {
    var i: i64 = 0;
    while i < src.len {
        dst[i] = charge(src[i]);
        i += 1;
    }
    return i;
}

export fn consume(src: u64[:], dst: u64[:], reps: u64) -> u64 {
    var t: u64 = 0;
    var sum: u64 = 0;
    var p: i64 = 0;
    while t < reps {
        let k = work(src, dst);
        if k > 0 {
            let v = dst[p];
            sum += v + (k as u64);
            src[p] = v * 65537 + t;
            p += 1;
            if p == k { p = 0; }
        }
        t += 1;
    }
    return sum;
}
fn main() {}
"""

ZIG_SOURCE = """fn charge(x: usize) usize {
BODY
}

fn work(src: []const usize, dst: []usize) usize {
    for (src, 0..) |x, i| dst[i] = charge(x);
    return src.len;
}

export fn fn_run_plain(a: [*]usize, b: [*]usize, n: usize, reps: usize) usize {
    const src = a[0..n];
    const dst = b[0..n];
    var sum: usize = 0;
    var p: usize = 0;
    for (0..reps) |t| {
        const k = work(src, dst);
        if (k > 0) {
            const v = dst[p];
            sum += v + k;
            src[p] = v * 65537 + t;
            p += 1;
            if (p == k) p = 0;
        }
    }
    return sum;
}
"""

BLOOD = """namespace consumer

fn charge(x: u64) -> u64 {
BODY
}

fn work(src: [u64], mut dst: [u64]) -> u64 {
    let i = 0u64
    while i < src.len() {
        dst[i] = charge(src[i])
        i += 1
    }
    i
}

@export("consume")
pub fn consume(mut src: [u64], mut dst: [u64], reps: u64) -> u64 {
    let sum = 0u64
    let p = 0u64
    let t = 0u64
    while t < reps {
        let k = work(src, mut dst)
        if k > 0 {
            let v = dst[p]
            sum += v + k
            src[p] = v * 65537 + t
            p += 1
            if p == k { p = 0 }
        }
        t += 1
    }
    sum
}
"""

ADAPTERS = {
    "goose": """#include <stddef.h>
#include "go.h"
size_t fn_run_plain(size_t *src, size_t *dst, size_t n, size_t reps) {
    return consume((sl_u64){src, n}, (sl_u64){dst, n}, reps);
}
""",
    "blood": """#include <stdlib.h>
#include "out.h"
size_t fn_run_plain(size_t *src, size_t *dst, size_t n, size_t reps) {
    uint64_t value = consume(src, n, dst, n, reps);
    if (blood_last_trap_code() != 0) abort();
    return value;
}
""",
}


def source(task, mode):
    """Render a fixed scalar fixture before compiling the language-specific loop."""
    formula = FORMULAS[task]
    if mode in ("cpp", *ZIG):
        formula = formula.replace("let ", "const size_t " if mode == "cpp" else "const ")
        formula = formula.replace("if subtotal <= discount { return 0; }",
                                  "if (subtotal <= discount) return 0;")
        formula = formula.replace("if x % 113 == 17 { return x % 31 + 9; }",
                                  "if (x % 113 == 17) return x % 31 + 9;")
        template = CPP if mode == "cpp" else ZIG_SOURCE
    elif mode == "blood":
        formula = formula.replace(";", "")
        template = BLOOD
    else:
        template = {"rust": RUST, "goose": GOOSE}[mode]
    return template.replace("BODY", formula)


def build(folder, task, mode, cc, flags, san=False):
    """Return cc linker arguments relative to an existing, empty build directory."""
    if san and mode not in ("cpp", "goose"):
        raise ValueError(f"{mode} has no sanitizer build")
    folder = folder.resolve()
    text = source(task, mode)

    def run(*cmd, cwd=folder, env=None):
        sp.run(cmd, check=True, cwd=cwd, timeout=180, env=env, stdout=sp.DEVNULL)

    if mode == "cpp":
        (folder / "work.cpp").write_text(text)
        compiler = {"gcc": "g++", "clang": "clang++"}[cc]
        run(compiler, *flags, "-std=c++20", "-c", "work.cpp", "-o", "work.o")
        return ["work.o"]
    if mode == "rust":
        (folder / "work.rs").write_text(text)
        run("rustc", *RUST_FLAGS, "work.rs", "-o", "work.o")
        return ["work.o"]
    if mode in ZIG:
        (folder / "work.zig").write_text(text)
        run("zig", "build-obj", "work.zig", "-O", ZIG[mode], *ZIG_FLAGS, "-femit-bin=work.o")
        return ["work.o"]
    if mode == "goose":
        (folder / "work.goose").write_text(text)
        run("goose", "--standalone", "--header", "go.h", "-o", "work.c", "work.goose")
        run(cc, *flags, "-std=gnu11", "-c", "work.c", "-o", "work.o")
        payload = "work.o"
    else:
        assert mode == "blood"
        package = folder / "consumer"
        run("git", "init", "-q", "consumer")
        (package / "package.blood").write_text(PACKAGE)
        (package / "lib.blood").write_text(text)
        with TemporaryDirectory(dir=folder) as cache:
            run("blood", "build", "consumer", *BLOOD_FLAGS, cwd=package,
                env=dict(os.environ, BLOOD_CACHE_DIR=cache))
        for filename in ("work.a", "out.h"):
            (package / filename).rename(folder / filename)
        payload = "work.a"
    (folder / "adapter.c").write_text(ADAPTERS[mode])
    run(cc, *flags, "-std=c11", "-c", "adapter.c", "-o", "adapter.o")
    return ["adapter.o", payload, *LIBS]
