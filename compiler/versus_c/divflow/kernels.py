"""Generate the same eight calls as P3. Only the implementation of % varies."""
from pathlib import Path
import sys
import os
import subprocess as sp
from time import perf_counter_ns

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]/"trials/borrowlines"))
import bench
from common import BUNDLE, digest, stamp
from drafts import correct
from variant import recode, SCALE

bench.configure()
native, foreign = bench.native, bench.foreign
DRIVER = (BUNDLE/"driver.c").read_text()
assert DRIVER.count("reps > 128")==1
DRIVER = DRIVER.replace("reps > 128", "reps > 65536")
FLAGS = ["-O3","-march=native"]
ORDINARY = ("c", "d78", "scaled", "native", "scale")
GOOSE = ("goose", "fallback")
FOREIGN = ("cpp", "rust", "safe", "fast", "blood")

D78 = """#include <stddef.h>
#include <stdint.h>
static inline size_t reduce_once(size_t x, size_t d, size_t inv) {
    size_t q = (size_t)(((__uint128_t)x*inv) >> 64);
    size_t r = x-q*d;
    return r>=d ? r-d : r;
}
"""


def prepared(task, mode):
    if mode=="scaled":
        header = "#include <stdint.h>\n"+SCALE
        preparation = "const FlowScale inv = flow_prepare(modulus);"
        function = "flow_mod"
    else:
        assert mode=="d78"
        header = D78
        preparation = "const size_t inv = SIZE_MAX/modulus;"
        function = "reduce_once"
    for i, unit in enumerate(foreign.units(task,"c")):
        op = foreign.PREDICATES[task][i].removesuffix(" % modulus")
        # In the hand-written C baseline leave the first output unchanged.
        # Prepare before the loop only when at least one update is needed.
        assert unit.count(" % modulus")==4
        unit = unit.replace("    for (", "    if (len==1) return len;\n    "+preparation+"\n    for (")
        for value in ("xs[i]", "(old + x + prev)", op):
            expr = value+" % modulus"
            assert unit.count(expr)==1
            unit = unit.replace(expr, f"{function}({value}, modulus, inv)")
        yield header+unit


def source(task, mode):
    if mode in ("d78","scaled"):
        return list(prepared(task,mode))
    if mode in ("native","scale"):
        return correct(task)
    return foreign.source(task,"goose" if mode=="fallback" else mode)


def modes(cc):
    return ORDINARY + (GOOSE+FOREIGN if cc=="gcc" else ())


def name(cc,task,mode):
    return f"{cc}_{task}_{mode}"


def build(kit, folder, cc, task, mode, san=False):
    """Sources prepared before the build timer. Include compiler calls and linking."""
    assert mode in modes(cc)
    folder.mkdir()
    src = source(task,mode)
    flags = FLAGS+native.SAN if san else FLAGS
    if san and cc=="clang" and os.getenv("CLANG_SAN_RESOURCE"):
        flags = [*flags, "-resource-dir="+os.environ["CLANG_SAN_RESOURCE"]]

    def run(*args):
        active = [f for f in flags if f!="-no-pie" or "-c" not in args]
        sp.run([cc,*active,"-std=c11",*args],cwd=folder,check=True)

    (folder/"driver.c").write_text(DRIVER)
    c_units = []
    defines = []
    cpu = native.cpu_time()
    start = perf_counter_ns()
    if mode in ("native","scale","c","d78","scaled"):
        args = []
        for i,text in enumerate(foreign.units(task,"c") if mode=="c" else src):
            if mode in ("native","scale"):
                issued = bench.judge.generate(kit,"b4",text)
                assert issued
                sym = ("edge" if task=="E" else "run")+str(i)
                text = recode(issued,mode)+native.BRIDGE.replace("INDEX",str(i)).replace("CALL",sym)
            (folder/f"lib{i}.c").write_text(text)
            c_units.append(text)
            run("-c",f"lib{i}.c","-o",f"lib{i}.o")
            args.append(f"lib{i}.o")
    else:
        other = "goose" if mode=="fallback" else mode
        controls = [*flags,"-U__SIZEOF_INT128__"] if mode=="fallback" else flags
        args = foreign.build(folder,task,other,controls,san)
        if other in ("goose","blood"):
            defines = ["-D"+other.upper()]
        if mode in GOOSE:
            c_units = [(folder/n).read_text() for n in ("work.c","adapter.c")]
    run(*defines,"-I.","-c","driver.c","-o","driver.o")
    run("driver.o",*args,"-o","app")
    elapsed = perf_counter_ns()-start
    cpu = native.cpu_time()-cpu
    exe = folder/"app"
    if san:
        symbols = sp.check_output(["nm", exe], text=True)
        assert "__asan_report_load" in symbols and "__ubsan_handle_" in symbols
    return dict(name=name(cc,task,mode),cc=cc,task=task,mode=mode,ns=elapsed,child_ns=cpu,
                size=exe.stat().st_size,source=stamp(src),generated=stamp(c_units) if c_units else "",
                binary=digest(exe.read_bytes()))
