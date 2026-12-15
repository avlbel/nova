"""Run from compiler/versus_c/study, Linux x86-64, Python 3.11+."""

import csv
from pathlib import Path
import random
import re
import subprocess as sp
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import languages as lang
from languages import compare, intervals
from controls import variants, indices

PROBE = r"""
#include <stdio.h>
#include <string.h>
static long metric(const char *file, const char *name) {
    FILE *f = fopen(file,"r");
    long x=-1;
    char s[256];
    if(!f) return -1;
    while(fgets(s,sizeof s,f)){
        if(strncmp(s,name,strlen(name))==0){
            if(sscanf(s+strlen(name),"%ld",&x)!=1) x=-1;
            break;
        }
    }
    fclose(f);
    return x;
}
static long rss(void){ return metric("/proc/self/smaps_rollup","Rss:"); }
"""


def driver():
    return PROBE + ORIGINAL.replace(
        "size_t warm=fn_run(500000,99,w);",
        "long before=rss(); size_t warm=fn_run(n/4,99,w); long pre=rss();",
    ).replace(
        'printf("%lld %zu %zu %zu\\n",elapsed,result,warm,(size_t)CELL_BYTES);',
        r"""long post=rss(), peak=metric("/proc/self/status","VmHWM:");
        printf("%lld %zu %zu %zu %ld %ld %ld %ld\n",elapsed,result,warm,(size_t)CELL_BYTES,before,pre,post,peak);""",
    )


def app(d, key, code, objects=()):
    exe = d / key
    sp.run(
        [
            "cc",
            "-std=c11",
            "-D_DEFAULT_SOURCE",
            *lang.FLAGS,
            "-I",
            lang.HERE,
            "-I",
            d,
            "-x",
            "c",
            "-",
            "-x",
            "none",
            *objects,
            "-lm",
            "-ldl",
            "-pthread",
            "-o",
            exe,
        ],
        input="#include <stddef.h>\n" + code + driver(),
        text=True,
        check=True,
    )
    return exe


def goose(d, key, src, fn, row):
    path = d / (key + ".goose")
    path.write_text(src)
    sp.run(
        ["goose", "--standalone", "--header", d / "extra.h", "-o", d / "extra.c", path],
        check=True,
    )
    sp.run(["cc", *lang.FLAGS, "-c", d / "extra.c", "-o", d / "extra.o"], check=True)
    return app(
        d,
        key,
        f'#define GOOSE\n#include "extra.h"\n#define fn_run {fn}\n#define CELL_BYTES {row}\n',
        [d / "extra.o"],
    )


def measure(out, task, apps, cases, n, w, rounds):
    inputs = "".join(f"{n} {s} {w}\n" for (n, s, w), _ in cases)
    for m, exe in apps.items():
        got = sp.check_output([exe], input=inputs, text=True).split()
        if list(map(int, got)) != [v for _, v in cases]:
            raise ValueError((task, m))
    print(task, "verified", len(cases), list(apps), flush=True)
    rng = random.Random(876)
    for r in range(rounds):
        seed = 9123 + r
        sums = set()
        for m in rng.sample(list(apps), len(apps)):
            vals = list(
                map(int, sp.check_output([apps[m], str(n), str(seed), str(w)]).split())
            )
            assert len(vals) == 8 and min(vals[4:]) > 0, vals
            sums.add(tuple(vals[1:3]))
            out.writerow([task, n, w, r, seed, m, *vals])
        assert len(sums) == 1, (r, sums)


def assembly(exe, symbol):
    data = sp.check_output(["objdump", "-d", "--no-show-raw-insn", exe], text=True)
    for sym in (symbol + r"\.part\.0", symbol + "_g", symbol):
        match = re.search(
            r"^[0-9a-f]+ <(" + sym + r"(?:\.constprop\.\d+)?)>:\n(.+?)\n\n",
            data,
            re.M | re.S,
        )
        if match:
            ops = re.findall(r"^\s*[a-f0-9]+:\s+(\S+)", match[2], re.M)
            return [
                match[1],
                len(ops),
                sum(op.startswith("j") and op != "jmp" for op in ops),
                ops.count("call"),
                sum(op.startswith(("div", "idiv")) for op in ops),
            ]
    raise ValueError((symbol, exe))


def writer(f):
    out = csv.writer(f, lineterminator="\n")
    out.writerow(
        "task n width round seed mode ns hash warm cell init_kib warm_kib rss_kib hwm_kib".split()
    )
    return out


def cache_bench(d):
    lang.DRIVER = driver()
    libs = lang.foreign(d)
    assert len(libs) == 3
    with open("store.csv", "w") as f, open("assembly.csv", "w") as g:
        out = writer(f)
        asm = csv.writer(g, lineterminator="\n")
        asm.writerow(
            "task mode symbol instructions conditional_jumps calls divisions".split()
        )
        for kind in ("cache", "world"):
            apps = {
                m: lang.build(d, kind, m, libs)
                for m in ("c", "cpp", "rust", "goose", "nova")
            }
            if kind == "cache":
                options = variants(intervals.build(kind, "nova"))
                options["indices"] = indices(options["presence"])
                for m, code in options.items():
                    apps[m] = app(d, m, code)
                src = Path("version.goose").read_text()
                apps["version"] = goose(
                    d, "version", src, "version", "sizeof(Versioned_g)"
                )
                raw = (lang.HERE / "workloads.goose").read_text()
                raw = raw.replace(
                    "prev: u32, next: u32 }", "prev: u32, next: u32, unused: u32 }"
                )
                apps["padded"] = goose(d, "padded", raw, "cache", "sizeof(Entry_g)")
                reduced, n = re.subn(r" && p\[[^]]+\].id == [a-z_.]+", "", src)
                assert n == 5
                apps["nocmp"] = goose(
                    d, "nocmp", reduced, "version", "sizeof(Versioned_g)"
                )
            for m, exe in apps.items():
                sym = (
                    kind
                    if m in libs or m == "padded"
                    else "version"
                    if m in ("version", "nocmp")
                    else "fn_run"
                )
                asm.writerow([kind, m, *assembly(exe, sym)])
            measure(out, kind, apps, compare.cases(kind), 2000000, 16384, 31)


ORIGINAL = lang.DRIVER
if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        cache_bench(Path(tmp))
