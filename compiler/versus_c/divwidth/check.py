"""One process per successful batch, isolated child per expected abort."""
from collections import Counter
from itertools import product
import os
from pathlib import Path
import resource
import signal
import subprocess as sp
from tempfile import TemporaryDirectory

from prepare import emit, MODES
from inputs import ROOT, PROGRAMS, cases, expected, ZERO, MAX
from test_divwidth01 import TEXT

TRAPS = {  # first zero divisor, multiplication, capacity on n=0 width=2
    "world": ("16:17", "15:14", "10:17"),
    "pool": ("39:17", "37:14", "29:9"),
    "array": ("28:17", "26:14", "19:9"),
    "legacy": ("25:17", "23:14", None),
}
DRIVER = r"""
int main(void) {
    size_t n, r, w;
    while (scanf("%zu%zu%zu",&n,&r,&w)==3)
        printf("%zu\n",fn_run(n,r,w));
    return !feof(stdin);
}
"""
ARITH = r"""
int main(void) {
    uint64_t s=717821, a=UINT64_MAX;
    for (unsigned i=0;i<100000;++i) {
        s=s*6364136223846793005ull+1;
        a=a*2862933555777941757ull+3037000493ull;
        uint64_t bit=UINT64_C(1)<<(i%64);
        uint64_t ds[]={1, bit, bit+1, bit-1, s, UINT64_MAX};
        for (size_t j=0;j<sizeof(ds)/sizeof(*ds);++j) {
            uint64_t d=ds[j];
            if (!d) continue;
            uint64_t xs[]={0,1,a,UINT64_MAX,UINT64_MAX-1,d,d+1,d-1};
            FlowScale m=flow_prepare(d);
            for (size_t k=0;k<sizeof(xs)/sizeof(*xs);++k)
                if (flow_mod(xs[k],d,m)!=xs[k]%d) return 1;
        }
    }
}
"""


def compile_app(folder, text, cc, san, *flags):
    src, app = folder/"probe.c", folder/"probe"
    src.write_text(text)
    cmd = [cc, "-O3", "-march=native", "-std=c11", *flags]
    if san:
        cmd += ["-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-no-pie"]
        if cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
            cmd.append("-resource-dir="+os.environ["CLANG_SAN_RESOURCE"])
    sp.run([*cmd, src, "-o", app], check=True)
    if san:
        symbols = sp.check_output(["nm", app])
        assert b"__asan_report_" in symbols and b"__ubsan_handle_" in symbols
    return app


def test(app, rows, out="", error=""):
    data = "".join(f"{n} {r} {w}\n" for n, r, w in rows)
    run = sp.run([app], input=data, text=True, capture_output=True,
                 env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"))
    assert run.returncode == (-signal.SIGABRT if error else 0), (rows[:1], run.stderr)
    assert run.stderr == error, (rows[:1], run.stderr, error)
    assert run.stdout == out, (rows[:1], run.stdout[:80], out[:80])


def trap(app, args, site, reason):
    test(app, [args], error=f"{site}: Nova trap: {reason}\n")


def scalar(folder, mode, cc, san, flags, counts):
    app = compile_app(folder, emit(TEXT, mode)[0] + DRIVER.replace("fn_run", "fn_probe"),
                      cc, san, *flags)
    # First syntactic remainder is behind a short circuit, second reached at i=0.
    rows = [(0, MAX, 0), (1, 29, 5), (1, MAX, 1), (2, 30, 5), (2, 28, 5), (1, MAX, MAX-1)]
    test(app, rows, "0\n4\n0\n1\n4\n1\n")
    trap(app, (1, 29, 0), "6:11", "zero divisor")
    trap(app, (2, MAX, 2), "6:12", "overflow")
    counts["scalar"] += len(rows)+2


def main():
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    counts = Counter()
    rows = list(cases()) + [ZERO, (0, MAX, 0)]
    with TemporaryDirectory() as work:
        folder = Path(work)
        for cc, san in product(("gcc", "clang"), (False, True)):
            code = emit(TEXT, "guarded")[0]
            test(compile_app(folder, code+ARITH, cc, san), [])
            counts["arithmetic batches"] += 1
        for mode, flags in [(m, f) for m in MODES for f in ([], ["-U__SIZEOF_INT128__"])
                            if m != "base" or not f]:
            for cc, san in product(("gcc", "clang"), (False, True)):
                scalar(folder, mode, cc, san, flags, counts)
                for task, path in PROGRAMS.items():
                    code, sites = emit((ROOT/path).read_text(), mode)
                    zero, overflow, capacity = TRAPS[task]
                    out = "".join(f"{expected(task, *args)}\n" for args in rows)
                    for symbol in (("fn_run", "slow_run") if task=="world" else ("fn_run",)):
                        app = compile_app(folder, code+DRIVER.replace("fn_run", symbol),
                                          cc, san, *flags)
                        test(app, rows, out)
                        counts[symbol] += len(rows)
                        for n in ((1, 2**32) if task=="world" else (1,)):
                            trap(app, (n, 0, 0), zero, "zero divisor")
                            trap(app, (n, MAX, 0), overflow, "overflow")
                            counts["abort"] += 2
                        if capacity:
                            small = compile_app(folder, code+DRIVER.replace("fn_run", symbol),
                                                cc, san, *flags, "-DNOVA_CAP=1")
                            trap(small, (0, 42, 2), capacity, "stack capacity")
                            counts["capacity"] += 1
                print(mode, flags or "wide", cc, "asan+ubsan" if san else "native", "ok", flush=True)
    print(dict(counts))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    main()
