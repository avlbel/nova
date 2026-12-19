"""Build the submitted scalar rule with a fixed mapping loop and separate C driver."""
from array import array
import os
from pathlib import Path
import subprocess as sp
import sys
from time import perf_counter_ns

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from trials.repair.case import HERE, convert, dialect, digest
from nova01 import Compiler

FLAGS = ["-O3", "-march=native"]
SAN = ["-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-no-pie"]
C_LOOP = """
#ifdef __cplusplus
extern "C"
#endif
void batch(size_t n, size_t *a, size_t *out) {
    for (size_t i = 0; i < n; ++i) out[i] = rate(a[i]);
}
"""


MAP = """fn map_rates(xs: &Array<usize>, dst: &mut Array<usize>) -> usize {
    var i: usize = 0
    while i < xs.len {
        dst[i] = rate(xs[i])
        i = i + 1
    }
    return i
}
"""
BRIDGE = """
void batch(size_t n, size_t *a, size_t *out) {
    Array_0_usize src={.data=a,.len=n}, dst={.data=out,.len=n};
    if (fn_map_rates(&src,&dst) != n) abort();
}
"""


def source(lang, code):
    if lang == "array":
        return source("nova", code)+MAP
    convert(code, lang)
    stop = dialect(lang, "x == 911", 0)
    body = stop+"\n"+code+"\nreturn x % 64 + 1"
    if lang == "nova":
        return "fn rate(x: usize) -> usize {\n"+body+"\n}\n"
    if lang in ("c", "cpp"):
        return "#include <stddef.h>\nstatic size_t rate(size_t x) {\n"+body+";\n}\n"+C_LOOP
    if lang == "rust":
        return "fn rate(x: usize) -> usize {\n"+body+""";
}
#[no_mangle]
pub unsafe extern "C" fn batch(n: usize, a: *const usize, out: *mut usize) {
    let xs = std::slice::from_raw_parts(a, n);
    let dst = std::slice::from_raw_parts_mut(out, n);
    for (d, &x) in dst.iter_mut().zip(xs) { *d = rate(x); }
}
"""
    if lang == "goose":
        return "fn rate(x: u64) -> u64 {\n"+body+""";
}
export fn apply(xs: const u64[:], dst: u64[:]) -> i64 {
    var i: i64 = 0;
    while i < xs.len {
        dst[i] = rate(xs[i]);
        i += 1;
    }
    return i;
}
fn main() {}
"""
    assert lang == "go"
    return """package main
import "C"
import "unsafe"

func rate(x uint64) uint64 {
"""+body+"""
}

//export batch
func batch(n C.size_t, a, dst *C.size_t) {
    xs := unsafe.Slice(a,n)
    out := unsafe.Slice(dst,n)
    for i,x := range xs { out[i] = C.size_t(rate(uint64(x))) }
}
func main() {}
"""


def build(d, lang, code, sanitize=False):
    d = Path(d)
    d.mkdir(parents=True, exist_ok=True)
    flags = FLAGS+(SAN if sanitize else [])
    if sanitize and lang in ("go", "rust"):
        raise ValueError("foreign libraries not instrumented")

    def call(*args):
        sp.run(args, cwd=d, capture_output=True, check=True, timeout=90)

    start = perf_counter_ns()
    text = source(lang, code)
    if lang == "goose":
        (d/"work.goose").write_text(text)
        call("goose", "--standalone", "--header", "go.h", "-o", "go.c", "work.goose")
        call("cc", *flags, "-I.", "-DGOOSE", HERE/"driver.c", "go.c",
             "-lm", "-ldl", "-lpthread", "-o", "app")
    else:
        call("cc", *flags, "-std=c11", "-c", HERE/"driver.c", "-o", "driver.o")
        if lang in ("rust", "go"):
            if lang == "rust":
                (d/"work.rs").write_text(text)
                call("rustc", "--edition=2021", "-Copt-level=3", "-Ctarget-cpu=native",
                     "--crate-type=staticlib", "work.rs", "-o", "work.a")
            else:
                (d/"work.go").write_text(text)
                call("go", "build", "-buildmode=c-archive", "-o", "work.a", "work.go")
            call("cc", *flags, "driver.o", "work.a", "-ldl", "-lpthread", "-lm", "-o", "app")
        else:
            kernel = text
            if lang == "array":
                kernel = Compiler(text).build(library=True)+BRIDGE
            elif lang == "nova":
                kernel = Compiler(text).build(library=True)+C_LOOP.replace("rate(", "fn_rate(")
            (d/"work.c").write_text(kernel)
            cc, std = ("g++", "c++20") if lang == "cpp" else ("cc", "c11")
            call(cc, *flags, "-std="+std, "-c", "work.c", "-o", "work.o")
            call(cc, *flags, "driver.o", "work.o", "-o", "app")
    exe = d/"app"
    return exe, dict(source=digest(text), ns=perf_counter_ns()-start, size=exe.stat().st_size)


def invoke(exe, xs, reps=1):
    assert array("Q").itemsize == 8
    p = sp.run([exe, str(len(xs)), str(reps)], input=array("Q", xs).tobytes(),
               capture_output=True, check=True, timeout=30, cwd=exe.parent,
               env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"))
    values = array("Q")
    values.frombytes(p.stdout)
    elapsed, peak = map(int, p.stderr.split())
    assert len(values) == len(xs) and peak > 0
    return list(values), elapsed, peak
