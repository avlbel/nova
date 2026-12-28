"""Generate eight standalone exports per bundle. Never edit generated output."""
import os
import subprocess as sp
from tempfile import TemporaryDirectory

MODES = ("c", "cpp", "rust", "goose", "safe", "fast", "blood")
RUST_FLAGS = ["--edition=2021", "--crate-type=lib", "--emit=obj", "-Copt-level=3",
              "-Cpanic=abort", "-Ctarget-cpu=native"]
ZIG = {"safe": "ReleaseSafe", "fast": "ReleaseFast"}
ZIG_FLAGS = ["-mcpu=native", "-fPIC", "-fstrip", "-fllvm", "-fcompiler-rt"]
BLOOD_FLAGS = ["--release", "--emit", "staticlib", "--emit-header", "out.h", "-o", "work.a"]
GOOSE_FLAGS = ["--standalone", "--header", "go.h", "-o", "work.c", "work.goose"]
SYMBOLS = ", ".join(f'"client{i}"' for i in range(8))
PACKAGE = """Package {
    name: "bundle"
    version: "0.1.0"
    ffi: Ffi { symbols: [""" + SYMBOLS + """] }
}
"""
LIBS = ["-lm", "-ldl", "-pthread"]

# Canonical order, fixed independently of the participant's file names and edits.
PREDICATES = {
    "E": (
        "prev < limit && cur >= limit", "prev >= limit && cur < limit",
        "prev <= limit && cur > limit", "prev > limit && cur <= limit",
        "prev != limit && cur == limit", "prev == limit && cur != limit",
        "prev < cur && cur >= limit", "prev > cur && cur <= limit",
    ),
    "R": (
        "cur >= limit", "cur < limit", "cur > limit", "cur <= limit",
        "cur == limit", "cur != limit", "cur > 0 && cur < limit", "cur == 0 || cur >= limit",
    ),
}

C = """#include <stddef.h>

LINKsize_t applyID(size_t *QUAL xs, size_t *QUAL dst, size_t n, size_t m, size_t limit) {
    const size_t len = n < m ? n : m;
BODY
    return len;
}
"""
C_BODY = {
    "E": """    if (len) dst[0] = 0;
    for (size_t i = 1; i < len; ++i) {
        const size_t prev = xs[i-1], cur = xs[i];
        dst[i] = PRED ? i+1 : 0;
    }""",
    "R": """    size_t count = 0;
    for (size_t i = 0; i < len; ++i) {
        const size_t cur = xs[i];
        count = PRED ? count+1 : 0;
        dst[i] = count;
    }""",
}

RUST = """#[no_mangle]
pub unsafe extern "C" fn applyID(a: *mut usize, b: *mut usize, n: usize, m: usize,
                                 limit: usize) -> usize {
    let len = n.min(m);
    let xs = std::slice::from_raw_parts(a, len);
    let dst = std::slice::from_raw_parts_mut(b, len);
BODY
    len
}
"""
RUST_BODY = {
    "E": """    if let Some((head, tail)) = dst.split_first_mut() {
        *head = 0;
        for (i, ((&prev, &cur), out)) in xs.iter().zip(xs.iter().skip(1)).zip(tail).enumerate() {
            *out = if PRED { i+2 } else { 0 };
        }
    }""",
    "R": """    let mut count = 0;
    for (&cur, out) in xs.iter().zip(dst) {
        count = if PRED { count+1 } else { 0 };
        *out = count;
    }""",
}

ZIG_SOURCE = """export fn applyID(a: [*]usize, b: [*]usize, n: usize, m: usize, limit: usize) usize {
    const len = @min(n, m);
    const xs = a[0..len];
    const dst = b[0..len];
BODY
    return len;
}
"""
ZIG_BODY = {
    "E": """    if (len != 0) {
        dst[0] = 0;
        for (1..len) |i| {
            const prev = xs[i - 1];
            const cur = xs[i];
            dst[i] = if (PRED) i+1 else 0;
        }
    }""",
    "R": """    var count: usize = 0;
    for (xs, 0..) |cur, i| {
        count = if (PRED) count+1 else 0;
        dst[i] = count;
    }""",
}

GOOSE = """export fn clientID(xs: u64[:], dst: u64[:], limit: u64) -> i64 {
    var len = xs.len;
    if len > dst.len { len = dst.len; }
BODY
    return len;
}
"""
GOOSE_BODY = {
    "E": """    if len > 0 { dst[0] = 0; }
    var i: i64 = 1;
    while i < len {
        let prev = xs[i-1];
        let cur = xs[i];
        if PRED { dst[i] = (i+1) as u64; } else { dst[i] = 0; }
        i += 1;
    }""",
    "R": """    var count: u64 = 0;
    var i: i64 = 0;
    while i < len {
        let cur = xs[i];
        if PRED { count += 1; } else { count = 0; }
        dst[i] = count;
        i += 1;
    }""",
}

BLOOD = """@export("clientID")
pub fn clientID(xs: [u64], mut dst: [u64], limit: u64) -> u64 {
    let len = xs.len()
    if len > dst.len() { len = dst.len() }
BODY
    len
}
"""
BLOOD_BODY = {
    "E": """    if len > 0 { dst[0] = 0 }
    let i = 1u64
    while i < len {
        let prev = xs[i - 1]
        let cur = xs[i]
        dst[i] = if PRED { i + 1 } else { 0 }
        i += 1
    }""",
    "R": """    let count = 0u64
    let i = 0u64
    while i < len {
        let cur = xs[i]
        count = if PRED { count + 1 } else { 0 }
        dst[i] = count
        i += 1
    }""",
}


def units(task, mode):
    if mode not in MODES or task not in PREDICATES:
        raise ValueError((task, mode))
    if mode in ("c", "cpp"):
        template = C.replace("LINK", 'extern "C" ' if mode == "cpp" else "")
        template = template.replace("QUAL", "__restrict" if mode == "cpp" else "restrict")
        body = C_BODY[task]
    elif mode == "rust":
        template, body = RUST, RUST_BODY[task]
    elif mode in ZIG:
        template, body = ZIG_SOURCE, ZIG_BODY[task]
    elif mode == "goose":
        template, body = GOOSE, GOOSE_BODY[task]
    else:
        template, body = BLOOD, BLOOD_BODY[task]
    for i, pred in enumerate(PREDICATES[task]):
        if mode in ZIG:
            pred = pred.replace("&&", "and").replace("||", "or")
        yield template.replace("BODY", body).replace("ID", str(i)).replace("PRED", pred)


def source(task, mode):
    text = "\n".join(units(task, mode))
    if mode == "goose":
        return text + "\nfn main() {}\n"
    if mode == "blood":
        return "namespace bundle\n\n" + text
    return text


def adapter(mode):
    if mode == "goose":
        header = '#include "go.h"\n'
        call = "    return clientID((sl_u64){xs,n}, (sl_u64){dst,m}, limit);"
    elif mode == "blood":
        header = '#include "out.h"\n'
        call = """    uint64_t value = clientID(xs, n, dst, m, limit);
    if (blood_last_trap_code() != 0) abort();
    return value;"""
    else:
        raise ValueError(mode)
    wrapper = """size_t applyID(size_t *xs, size_t *dst, size_t n, size_t m, size_t limit) {
CALL
}
""".replace("CALL", call)
    return "#include <stdlib.h>\n" + header + "\n".join(wrapper.replace("ID", str(i)) for i in range(8))


def meta():
    return dict(rust=RUST_FLAGS, zig=ZIG_FLAGS, zig_modes=ZIG, blood=BLOOD_FLAGS, package=PACKAGE,
                goose=GOOSE_FLAGS, libs=LIBS, adapters={m: adapter(m) for m in ("goose", "blood")})


def build(folder, task, mode, flags, san=False):
    """Build trusted fixtures only. The caller adds instrumentation flags and links the driver."""
    if san and mode not in ("c", "cpp", "goose"):
        raise ValueError(f"{mode} has no sanitizer build")
    folder = folder.resolve()

    def run(*cmd, cwd=folder, env=None):
        sp.run(cmd, check=True, cwd=cwd, env=env, stdout=sp.DEVNULL)

    if mode in ("c", "cpp"):
        cc, standard = ("gcc", "-std=c11") if mode == "c" else ("g++", "-std=c++20")
        objects = []
        for i, text in enumerate(units(task, mode)):
            src, obj = f"work{i}.{mode}", f"work{i}.o"
            (folder / src).write_text(text)
            run(cc, *flags, standard, "-c", src, "-o", obj)
            objects.append(obj)
        return objects

    text = source(task, mode)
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
        run("goose", *GOOSE_FLAGS)
        run("gcc", *flags, "-std=gnu11", "-c", "work.c", "-o", "work.o")
        payload = "work.o"
    else:
        package = folder / "bundle"
        run("git", "init", "-q", "bundle")
        (package / "package.blood").write_text(PACKAGE)
        (package / "lib.blood").write_text(text)
        with TemporaryDirectory(dir=folder) as cache:
            run("blood", "build", "bundle", *BLOOD_FLAGS, cwd=package,
                env=dict(os.environ, BLOOD_CACHE_DIR=cache))
        for filename in ("work.a", "out.h"):
            (package / filename).rename(folder / filename)
        payload = "work.a"
    (folder / "adapter.c").write_text(adapter(mode))
    run("gcc", *flags, "-std=c11", "-c", "adapter.c", "-o", "adapter.o")
    return ["adapter.o", payload, *LIBS]
