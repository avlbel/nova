"""One standalone implementation per task and mode. No LTO with the driver."""
import os
from string import Template
import subprocess as sp
from tempfile import TemporaryDirectory

MODES = ("c", "simple", "cpp", "rust", "goose", "safe", "fast", "blood")
SANITIZABLE = ("c", "simple", "cpp", "goose")
RUST_FLAGS = ["--edition=2021", "--crate-type=lib", "--emit=obj", "-Copt-level=3",
              "-Cpanic=abort", "-Ctarget-cpu=native"]
ZIG = {"safe": "ReleaseSafe", "fast": "ReleaseFast"}
ZIG_FLAGS = ["-mcpu=native", "-fPIC", "-fstrip", "-fllvm", "-fcompiler-rt"]
BLOOD_FLAGS = ["--release", "--emit", "staticlib", "--emit-header", "out.h", "-o", "work.a"]
GOOSE_FLAGS = ["--standalone", "--header", "go.h", "-o", "work.c", "work.goose"]
PACKAGE = """Package {
    name: "radix"
    version: "0.1.0"
    ffi: Ffi { symbols: ["accumulate"] }
}
"""
LIBS = ["-lm", "-ldl", "-pthread"]

# Name, input offset (words), radix. Last column is the last word of the row.
FIELDS = {"S": [("net", 1, 524288)], "T": [("fuel", 2, 262144), ("pay", 3, 524288)]}
PREDICATES = {
    "flat": {"S": "xs[i] != xs[i + 2]", "T": "xs[i + 1] < xs[i + 4]"},
    "row": {"S": "a[0] != b[0]", "T": "a[1] < b[0]"},
}

C_HEADER = """#include <stddef.h>
#include <stdint.h>

"""
C_SOLVE = """${link}void solve(const void *$qual words, size_t n, int64_t *$qual out) {
    const int32_t *xs = (const int32_t *)words;
    int32_t count = 0;
"""
SIMPLE = C_HEADER + """static inline void add(int32_t x, int32_t base, int32_t *hi, int32_t *lo) {
    *hi += x / base;
    *lo += x % base;
    *hi += *lo / base;
    *lo %= base;
}

""" + C_SOLVE + """    int32_t hi_$name = 0, lo_$name = 0;
    for (size_t j = 0; j + 1 < n; ++j) {
        const size_t i = j * $width;
        if ($test) {
            ++count;
            add(xs[i + $col], $base, &hi_$name, &lo_$name);
        }
    }
    out[0] = count;
    out[$high] = hi_$name;
    out[$low] = lo_$name;
$pad
}
"""
C = C_HEADER + """static inline int pending(int64_t v, int64_t base) {
    return 0 < v && v < base;
}

""" + C_SOLVE + """    int64_t sum_$name = 0;
    const size_t pairs = n ? n - 1 : 0;
    for (size_t j = 0; j < pairs; ++j) {
        const size_t i = j * $width;
        const int take = $test;
        count += take;
        sum_$name += xs[i + $col] & -take;
    }
    const int64_t r_$name = (uint64_t)sum_$name & ($base - 1);
    int64_t v_$name = r_$name;
    size_t j = pairs;
    while (j && ($pending)) {
        const size_t i = --j * $width;
        if ($test) {
            if (pending(v_$name, $base)) v_$name -= xs[i + $col] % $base;
        }
    }
    out[0] = count;
    const int64_t lo_$name = v_$name >= $base ? r_$name - $base : r_$name;
    out[$high] = (sum_$name - lo_$name) / $base;
    out[$low] = lo_$name;
$pad
}
"""

RUST = """fn pending(v: i64, base: i64) -> bool {
    0 < v && v < base
}

#[no_mangle]
pub unsafe extern "C" fn solve(words: *const std::ffi::c_void, n: usize, out: *mut i64) {
    let rows = std::slice::from_raw_parts(words.cast::<[i32; $width]>(), n);
    let pairs = rows.iter().zip(rows.iter().skip(1));
    let mut count = 0i64;
    let mut sum_$name = 0i64;
    for (a, b) in pairs.clone() {
        let take = $test;
        count += i64::from(take);
        sum_$name += if take { i64::from(a[$col]) } else { 0 };
    }
    let r_$name = sum_$name.rem_euclid($base);
    let mut v_$name = r_$name;
    for (a, b) in pairs.rev() {
        if !($pending) { break; }
        if $test {
            if pending(v_$name, $base) { v_$name -= i64::from(a[$col]) % $base; }
        }
    }
    let mut result = [0i64; 5];
    result[0] = count;
    let lo_$name = if v_$name >= $base { r_$name - $base } else { r_$name };
    result[$high] = (sum_$name - lo_$name) / $base;
    result[$low] = lo_$name;
    out.cast::<[i64; 5]>().write(result);
}
"""

ZIG_SOURCE = """fn pending(v: i64, base: i64) bool {
    return 0 < v and v < base;
}

export fn solve(words: [*]const [$width]i32, n: usize, out: *[5]i64) void {
    const rows = words[0..n];
    const pairs = n -| 1;
    var count: i64 = 0;
    var sum_$name: i64 = 0;
    for (0..pairs) |i| {
        const a = rows[i];
        const b = rows[i + 1];
        const take = $test;
        count += @intFromBool(take);
        sum_$name += if (take) @as(i64, a[$col]) else 0;
    }
    const r_$name = @mod(sum_$name, $base);
    var v_$name = r_$name;
    var i = pairs;
    while (i > 0 and ($pending)) {
        i -= 1;
        const a = rows[i];
        const b = rows[i + 1];
        if ($test) {
            if (pending(v_$name, $base)) { v_$name -= @rem(@as(i64, a[$col]), $base); }
        }
    }
    out[0] = count;
    const lo_$name = if (v_$name >= $base) r_$name - $base else r_$name;
    out[$high] = @divExact(sum_$name - lo_$name, $base);
    out[$low] = lo_$name;
$pad
}
"""

GOOSE = """import std;

fn pending(v: i64, base: i64) -> bool {
    return 0 < v && v < base;
}

export fn accumulate(xs: const i32[:], dst: i64[:]) -> i64 {
    var count: i64 = 0;
    var sum_$name: i64 = 0;
    var i: i64 = 0;
    while i + $width < xs.len {
        if $test {
            count += 1;
            sum_$name += xs[i + $col];
        }
        i += $width;
    }
    let r_$name = sum_$name % $base;
    var v_$name = r_$name;
    while i > 0 && ($pending) {
        i -= $width;
        if $test {
            if pending(v_$name, $base) { v_$name -= rem(xs[i + $col] as i64, $base); }
        }
    }
    var lo_$name = r_$name;
    if v_$name >= $base { lo_$name -= $base; }
    dst[$high] = (sum_$name - lo_$name) / $base;
    dst[$low] = lo_$name;
$pad
    return count;
}

fn main() {}
"""

BLOOD = """namespace radix

fn pending(v: i64, base: i64) -> bool {
    0 < v && v < base
}

@export("accumulate")
pub fn accumulate(xs: [i32], mut dst: [i64]) -> i64 {
    let count = 0i64
    let sum_$name = 0i64
    let i = 0u64
    while i + $width < xs.len() {
        if $test {
            count += 1
            sum_$name += xs[i + $col].to_i64()
        }
        i += $width
    }
    let r_$name = sum_$name & $mask
    let v_$name = r_$name
    while i > 0 && ($pending) {
        i -= $width
        if $test {
            if pending(v_$name, $base) { v_$name -= xs[i + $col].to_i64() % $base }
        }
    }
    let lo_$name = if v_$name >= $base { r_$name - $base } else { r_$name }
    dst[$high] = (sum_$name - lo_$name) / $base
    dst[$low] = lo_$name
$pad
    count
}
"""

TEMPLATES = {"c": C, "cpp": C, "simple": SIMPLE, "rust": RUST,
             "goose": GOOSE, "blood": BLOOD, **dict.fromkeys(ZIG, ZIG_SOURCE)}


def width(task):
    return FIELDS[task][-1][1] + 1


def source(task, mode):
    """Expand each line containing $name once per column, in field order."""
    if task not in FIELDS or mode not in MODES:
        raise ValueError((task, mode))
    first = int(mode not in ("goose", "blood"))  # adapters return the count separately
    fields = [dict(name=name, col=col, base=base, mask=base-1, high=first+2*i, low=first+2*i+1)
              for i, (name, col, base) in enumerate(FIELDS[task])]
    join = " or " if mode in ZIG else " || "
    pending = join.join(f"pending(v_{name}, {base})" for name, _, base in FIELDS[task])
    view = "row" if mode == "rust" or mode in ZIG else "flat"
    pad = "    out[3] = 0;\n    out[4] = 0;"
    if not first:
        end = "" if mode == "blood" else ";"
        pad = f"    dst[2] = 0{end}\n    dst[3] = 0{end}"
    args = dict(width=width(task), pending=pending, test=PREDICATES[view][task],
                pad=pad if task == "S" else "", link='extern "C" ' if mode == "cpp" else "",
                qual="__restrict" if mode == "cpp" else "restrict")
    return "".join(Template(line).substitute(args, **field)
                   for line in TEMPLATES[mode].splitlines(True)
                   for field in (fields if "$name" in line else [{}]))


def adapter(task, mode):
    if mode == "goose":
        header = "go.h"
        call = """    out[0] = accumulate((sl_i32){(int32_t *)words, n * $width}, (sl_i64){out + 1, 4});"""
    elif mode == "blood":
        header = "out.h"
        call = """    int64_t count = accumulate(words, n * $width, out + 1, 4);
    if (blood_last_trap_code() != 0) abort();
    out[0] = count;"""
    else:
        raise ValueError(mode)
    return Template("""#include <stdlib.h>
#include <stdint.h>
#include "$header"

void solve(const void *words, size_t n, int64_t *out) {
$call
}
""").substitute(header=header, call=Template(call).substitute(width=width(task)))


def meta():
    return dict(rust=RUST_FLAGS, zig=ZIG_FLAGS, zig_modes=ZIG, blood=BLOOD_FLAGS, package=PACKAGE,
                goose=GOOSE_FLAGS, libs=LIBS, adapters={
                    task: {mode: adapter(task, mode) for mode in ("goose", "blood")} for task in FIELDS})


def build(folder, task, mode, flags, san=False):
    """Build trusted fixtures only. The caller adds instrumentation flags and links the driver."""
    if san and mode not in SANITIZABLE:
        raise ValueError(f"{mode} has no sanitizer build")
    folder = folder.resolve()

    def run(*cmd, cwd=folder, env=None):
        sp.run(cmd, check=True, cwd=cwd, env=env, stdout=sp.DEVNULL)

    text = source(task, mode)
    if mode in ("c", "simple", "cpp"):
        cc, standard, src = (("g++", "-std=c++20", "work.cpp") if mode == "cpp"
                             else ("gcc", "-std=c11", "work.c"))
        (folder / src).write_text(text)
        run(cc, *flags, standard, "-c", src, "-o", "work.o")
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
        run("goose", *GOOSE_FLAGS)
        run("gcc", *flags, "-std=gnu11", "-c", "work.c", "-o", "work.o")
        payload = "work.o"
    else:
        package = folder / "radix"
        run("git", "init", "-q", "radix")
        (package / "package.blood").write_text(PACKAGE)
        (package / "lib.blood").write_text(text)
        with TemporaryDirectory(dir=folder) as cache:
            run("blood", "build", "radix", *BLOOD_FLAGS, cwd=package,
                env=dict(os.environ, BLOOD_CACHE_DIR=cache))
        for filename in ("work.a", "out.h"):
            (package / filename).rename(folder / filename)
        payload = "work.a"
    (folder / "adapter.c").write_text(adapter(task, mode))
    run("gcc", *flags, "-std=c11", "-c", "adapter.c", "-o", "adapter.o")
    return ["adapter.o", payload, *LIBS]
