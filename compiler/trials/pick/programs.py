"""Tie the exact final modules to a public class mapping and hand-written references."""
from hashlib import sha256
from pathlib import Path
import subprocess as sp
from time import perf_counter_ns

from nova01 import Compiler
from trials.pick.case import DATA, HERE, SEATS, digest, module, parse
from trials.pick.oracle import manual
from trials.pick.score import tables
from trials.repair.native import FLAGS, SAN

DRIVER = HERE.parent/"repair/driver.c"
REFS = ("c", "cpp", "rust", "go", "goose")


def final_programs(*, data=DATA, seats=SEATS, tables=tables, parse=parse):
    _, matches = tables()
    names, apps, owners = {}, {}, {}
    for m in data:
        for mode in REFS:
            apps[mode+"_"+m] = (m, mode, "")
        for s in seats:
            code, ok = matches[s,m,"final"]
            if ok:
                parse(m, code)
                name = names.setdefault((m,code), "nova_"+m+"_"+s)
                apps[name] = (m, "nova", code)
                owners[s,m] = name
    return apps, owners


def source(m, mode, code, *, data=DATA, manual=manual, parse=parse, module=module):
    if mode == "nova":
        parse(m,code)
        return module(m,code)+"""fn classes(xs: &Array<usize>, dst: &mut Array<usize>) -> usize {
    var i: usize = 0
    while i < xs.len {
        dst[i] = rule(xs[i]) / WIDTH
        i = i + 1
    }
    return i
}
""".replace("WIDTH",str(data[m][0]))
    if mode == "c":
        return manual(m)
    if mode == "cpp":
        return manual(m).replace("*restrict ", "*").replace("void batch", 'extern "C" void batch')
    if mode == "rust":
        return manual(m, """
fn level(x: usize) -> usize {
    if x == 0 {return 0;}
    if x == KEY1 {return VAL1/WIDTH;}
    if x == KEY2 {return VAL2/WIDTH;}
    (x%97+1)/WIDTH
}
#[no_mangle]
pub unsafe extern "C" fn batch(n: usize, a: *const usize, dst: *mut usize) {
    let xs = std::slice::from_raw_parts(a,n);
    let ys = std::slice::from_raw_parts_mut(dst,n);
    for (out,&x) in ys.iter_mut().zip(xs) { *out = level(x); }
}
""")
    if mode == "goose":
        return manual(m, """
fn level(x: u64) -> u64 {
    if x == 0 {return 0;}
    if x == KEY1 {return VAL1/WIDTH;}
    if x == KEY2 {return VAL2/WIDTH;}
    return (x%97+1)/WIDTH;
}
export fn apply(xs: const u64[:], dst: u64[:]) -> i64 {
    var i: i64 = 0;
    while i < xs.len {
        dst[i] = level(xs[i]);
        i += 1;
    }
    return i;
}
fn main() {}
""")
    if mode == "go":
        return manual(m, """
package main
import "C"
import "unsafe"

func level(x C.size_t) C.size_t {
    if x == 0 {return 0}
    if x == KEY1 {return VAL1/WIDTH}
    if x == KEY2 {return VAL2/WIDTH}
    return (x%97+1)/WIDTH
}

//export batch
func batch(n C.size_t, a,dst *C.size_t) {
    xs := unsafe.Slice(a,n)
    ys := unsafe.Slice(dst,n)
    for i,x := range xs { ys[i] = level(x) }
}
func main() {}
""")
    raise ValueError(mode)


BRIDGE = """
void batch(size_t n, size_t *a, size_t *dst) {
    Array_0_usize xs={.data=a,.len=n}, ys={.data=dst,.len=n};
    if (fn_classes(&xs, &ys) != n) abort();
}
"""


def build(folder, m, mode, code, instrument, *, source=source, driver=DRIVER):
    if instrument and mode in ("rust","go"):
        raise ValueError("foreign libraries not instrumented")
    folder.mkdir()
    flags = FLAGS+(SAN if instrument else [])

    def run(*cmd):
        sp.run(cmd, check=True, cwd=folder, timeout=100)

    start = perf_counter_ns()
    text = source(m,mode,code)
    if mode == "goose":
        (folder/"work.goose").write_text(text)
        run("goose", "--standalone", "--header", "go.h", "-o", "work.c", "work.goose")
        run("cc", *flags, "-DGOOSE", "-I.", driver, "work.c", "-lm", "-ldl", "-lpthread", "-o", "app")
    else:
        run("cc", *flags, "-std=c11", "-c", driver, "-o", "driver.o")
        if mode in ("rust", "go"):
            if mode == "rust":
                (folder/"work.rs").write_text(text)
                run("rustc", "--edition=2021", "-Copt-level=3", "-Ctarget-cpu=native",
                    "--crate-type=staticlib", "work.rs", "-o", "work.a")
            else:
                (folder/"work.go").write_text(text)
                run("go","build","-buildmode=c-archive","-o","work.a","work.go")
            run("cc", *flags, "driver.o", "work.a", "-ldl", "-lpthread", "-lm", "-o", "app")
        else:
            ct = Compiler(text).build(True)+BRIDGE if mode=="nova" else text
            (folder/"work.c").write_text(ct)
            cc, std = ("g++", "c++20") if mode == "cpp" else ("cc","c11")
            run(cc, *flags, "-std="+std, "-c", "work.c", "-o", "work.o")
            run(cc, *flags, "driver.o", "work.o", "-o", "app")
    elapsed = perf_counter_ns()-start
    exe = folder/"app"
    return dict(name=folder.name, module=m, mode=mode, ns=elapsed, size=exe.stat().st_size,
                source=digest(text), driver=sha256(driver.read_bytes()).hexdigest(),
                binary=sha256(exe.read_bytes()).hexdigest())
