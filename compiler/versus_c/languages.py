"""One Linux x86-64 clock and one independent oracle for five native languages."""
import csv
import random
import shutil
import statistics
import subprocess as sp
import sys
import tempfile
from pathlib import Path

import compare
import intervals

HERE = compare.HERE
FLAGS = ["-O3", "-march=native"]
DRIVER = r"""
#include <time.h>
#include <stdio.h>
#include <stdlib.h>
static long long now(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) abort();
    return t.tv_sec * 1000000000LL + t.tv_nsec;
}
int main(int argc, char **argv) {
#ifdef GOOSE
    goose_init(argc, argv);
#endif
    if (argc==1) {
        size_t n,r,w;
        while (scanf("%zu%zu%zu",&n,&r,&w)==3)
            printf("%zu\n",(size_t)fn_run(n,r,w));
    } else {
        if (argc!=4) abort();
        size_t n=atoi(argv[1]), r=atoi(argv[2]), w=atoi(argv[3]);
        size_t warm=fn_run(500000,99,w);
        long long start=now();
        size_t result=fn_run(n,r,w);
        long long elapsed=now()-start;
        printf("%lld %zu %zu %zu\n",elapsed,result,warm,(size_t)CELL_BYTES);
    }
#ifdef GOOSE
    goose_exit();
#endif
}
"""


def foreign(d):
    result = {}
    if shutil.which("g++"):
        obj = d/"cpp.o"
        sp.run(["g++", "-std=c++17", *FLAGS, "-c", HERE/"workloads.cpp", "-o", obj], check=True)
        result["cpp"] = [obj, "-lstdc++"]
    if shutil.which("rustc"):
        obj = d/"rust.a"
        sp.run(["rustc", "--edition=2021", "-Copt-level=3", "-Ctarget-cpu=native",
                "--crate-type=staticlib", HERE/"workloads.rs", "-o", obj], check=True)
        result["rust"] = [obj]
    if shutil.which("goose"):
        obj = d/"goose.o"
        sp.run(["goose", "--standalone", "--header", d/"work.h", "-o",
                d/"work.c", HERE/"workloads.goose"], check=True)
        sp.run(["cc", *FLAGS, "-c", d/"work.c", "-o", obj], check=True)
        result["goose"] = [obj]
    return result


def build(d, kind, mode, libs):
    exe = d/f"{kind}_{mode}"
    if mode in libs:
        if mode == "goose":
            code = '#define GOOSE\n#include "work.h"\n'
            code += '_Static_assert(sizeof(Actor_g)==16 && sizeof(Entry_g)==16,"rows");\n'
        else:
            code = f"extern size_t {kind}(size_t,size_t,size_t);\n"
        code += f"#define fn_run {kind}\n#define CELL_BYTES 16\n"
    else:
        code = intervals.build(kind, "c" if mode == "c" else "nova", birth=mode=="nova")
    sp.run(["cc", "-std=c11", "-D_DEFAULT_SOURCE", *FLAGS, "-I", HERE, "-I", d,
            "-x", "c", "-", "-x", "none", *libs.get(mode, []), "-lm", "-ldl",
            "-pthread", "-o", exe], input="#include <stddef.h>\n"+code+DRIVER,
           text=True, check=True)
    return exe


def run(d):
    libs = foreign(d)
    modes = ["c", *libs, "previous", "nova"]
    kinds = ("world", "cache")
    apps = {(k,m): build(d,k,m,libs) for k in kinds for m in modes}
    for k in kinds:
        cases = compare.cases(k)
        inputs = "".join(f"{n} {r} {w}\n" for (n,r,w),_ in cases)
        for m in modes:
            got = sp.check_output([apps[k,m]],input=inputs,text=True).split()
            if list(map(int,got)) != [v for _,v in cases]:
                raise ValueError((k,m))
            print(k,m,"passed",file=sys.stderr,flush=True)
    rng = random.Random(2481)
    out = csv.writer(sys.stdout,lineterminator="\n")
    out.writerow("kind width events round seed mode ns hash warm cell bytes".split())
    for width,n in [(32,500000),(4096,500000),(16384,2000000)]:
        times = {}
        for r in range(21):
            seed = 9123+r
            for k in rng.sample(kinds,len(kinds)):
                hashes = set()
                for m in rng.sample(modes,len(modes)):
                    ns,h,warm,cell = map(int,sp.check_output(
                        [apps[k,m],str(n),str(seed),str(width)]).split())
                    times[k,m,r] = ns
                    hashes.add((h,warm))
                    out.writerow([k,width,n,r,seed,m,ns,h,warm,cell,
                                  cell*width*(2 if k=="cache" else 1)])
                if len(hashes)!=1:
                    raise ValueError((k,r))
        sys.stdout.flush()
        for k in kinds:
            for m in modes:
                ns = [times[k,m,r] for r in range(21)]
                ratio = [times[k,"nova",r]/v for r,v in enumerate(ns)]
                print(width,k,m,round(statistics.median(ns)/1e6,3),
                      round(100*(statistics.median(ratio)-1),2),
                      sum(v<1 for v in ratio),file=sys.stderr,flush=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp))
