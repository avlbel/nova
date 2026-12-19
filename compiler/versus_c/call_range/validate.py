"""Cross-check diagnostics, exact writes before an abort and once-only argument evaluation."""

import argparse
from array import array
from collections import Counter
import os
from pathlib import Path
from shlex import split
import signal
import subprocess as sp
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nova01 import Compiler
from versus_c.call_range.measure import first, nova, oracle
from versus_c.call_range.project import ProjectCompiler

EFFECTS = """
fn plus(x: usize) -> usize { return x + 1 }
fn tick(dst: &mut Array<usize>) -> usize {
    dst[0] = dst[0] + 1
    return dst[0]
}
fn both(dst: &mut Array<usize>, want: bool) -> bool {
    return want && plus(tick(dst) % 512) > 0
}
fn checked(x: int[0..17]) -> usize { return x }
fn forward(x: usize) -> usize { return checked(x) }
"""

DRIVER = r"""
#include <fcntl.h>
#include <sys/mman.h>
#include <unistd.h>
_Static_assert(sizeof(size_t)*8==WIDTH,"width");
_Static_assert(sizeof(S_Box)==sizeof(size_t),"input record");
int main(int argc,char **argv) {
    if(argc!=4) return 2;
    size_t n=strtoull(argv[2],NULL,10), cap=strtoull(argv[3],NULL,10);
    if(n>65536 || cap>n+3) return 3;
    int fd=open("result",O_RDWR);
    if(fd<0) return 4;
    size_t bytes=(n+4)*sizeof(size_t);
    size_t *out=mmap(NULL,bytes,PROT_READ|PROT_WRITE,MAP_SHARED,fd,0);
    if(out==MAP_FAILED) return 5;
    Array_0_usize dst={.data=out,.len=cap};
    if(*argv[1]=='e') {
        out[0]=0;
        if(fn_both(&dst,false) || out[0]!=0) return 6;
        if(!fn_both(&dst,true) || out[0]!=1) return 7;
    } else if(*argv[1]=='f') {
        out[0]=fn_forward(n);
    } else if(*argv[1]=='r') {
        out[0]=fn_rule(SIZE_MAX);
    } else {
        S_Box *in=calloc(n+1,sizeof(S_Box));
        if(!in || fread(in,sizeof(S_Box),n,stdin)!=n) return 8;
        Array_0_Box src={.data=in,.len=n};
        if(fn_classes(&src,&dst)!=n) return 9;
        free(in);
    }
    return munmap(out,bytes) || close(fd);
}
"""


def cases(bits):
    top = 2**bits - 1
    for m, code in first().items():
        yield (
            m,
            code,
            oracle.MAXIMA[m],
            lambda x, m=m: oracle.expected(m, x),
            ("5:8" if m != "C" else "5:9", "overflow"),
        )
    # Same input, different first operations and messages.
    yield (
        "left",
        "x - 1 + (1 / x)",
        255,
        lambda x: (x - 1 + 1 // x if x else ("5:8", "overflow")),
        top - 1,
    )
    yield (
        "right",
        "(1 / x) + (x - 1)",
        255,
        lambda x: (1 // x + x - 1 if x else ("5:9", "zero divisor")),
        top - 1,
    )
    yield (
        "divide",
        "311 / (x % 17)",
        255,
        lambda x: 311 // (x % 17) if x % 17 else ("5:8", "zero divisor"),
        ("5:8", "zero divisor"),
    )


def probes(m, high, expected, raw):
    yield "e", [0], 1, [1], None
    yield "f", [0] * 17, 1, [17], None
    yield "f", [0] * 18, 1, [], ("24:1", "range int[0..17]")
    yield (
        "r",
        [0],
        1,
        ([] if isinstance(raw, tuple) else [raw]),
        (raw if isinstance(raw, tuple) else None),
    )
    all_success = [x for x in range(high + 1) if not isinstance(expected(x), tuple)]
    tests = [
        ([], 0),
        ([1], 1),
        ([high], 3),
        ([1, 2], 0),
        ([1, 2, 3], 2),
        ([1, 2, 3], 6),
        (all_success, len(all_success)),
        (list(reversed(all_success)), len(all_success) + 1),
    ]
    for cap in (0, 1, 2, 3, 4):
        tests.append(([1, 2, 0, 3], cap))
    for xs, cap in tests:
        values = []
        stop = None
        for i, x in enumerate(xs):
            value = expected(x)
            if isinstance(value, tuple):
                stop = value
                break
            if i >= cap:
                stop = ("10:9", "index out of range")
                break
            values.append(value)
        yield "m", xs, cap, values, stop


def run_tests(exe, tests, bits, runner):
    assert sys.byteorder == "little"
    kind = "I" if bits == 32 else "Q"
    assert array(kind).itemsize * 8 == bits
    counts = Counter()
    sentinel = (1 << bits) - 1
    dest = exe.parent / "result"
    for action, xs, cap, want, error in tests:
        n = len(xs)
        before = array(kind, [sentinel]) * (n + 4)
        dest.write_bytes(before.tobytes())
        p = sp.run(
            [*split(runner), str(exe), action, str(n), str(cap)],
            input=array(kind, xs).tobytes(),
            capture_output=True,
            timeout=25,
            cwd=exe.parent,
            env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"),
        )
        assert not p.stdout
        if error is None:
            assert p.returncode == 0 and not p.stderr, (action, n, p.returncode, p.stderr)
        else:
            assert p.returncode == -signal.SIGABRT, (action, n, p.returncode, p.stderr)
            line = f"{error[0]}: Nova trap: {error[1]}".encode()
            assert p.stderr.splitlines()[0] == line, (action, n, line, p.stderr)
            if not runner:
                assert p.stderr == line + b"\n"
        before[: len(want)] = array(kind, want)
        assert dest.read_bytes() == before.tobytes(), (action, n, cap, error)
        counts["stops" if error else "success"] += 1
        counts["words"] += len(want)
    return counts


def validate(bits=64, cc="cc", runner="", sanitize=False, width=False):
    variants = (Compiler, ProjectCompiler)
    if width:
        from versus_c.call_range.width import WordCompiler, NarrowCompiler

        variants = (Compiler, WordCompiler, NarrowCompiler)
    flags = (
        ["-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-no-pie"] if sanitize else []
    )
    totals = Counter()
    with tempfile.TemporaryDirectory() as work:
        exe = Path(work) / "app"
        for m, expr, high, oracle_fn, raw in cases(bits):
            src = nova(expr, high) + EFFECTS
            tests = list(probes(m, high, oracle_fn, raw))
            for cls in variants:
                c = cls(src)
                code = c.build(True)
                if cls is Compiler:
                    base = c
                else:
                    assert base.info == c.info
                    assert {k for k, t in c.done.items() if base.done[k] != t} == {
                        "classes",
                        "both",
                    }
                    assert len(c.uses) == 2
                    if width:
                        changed = [use.owner for use, _ in c.inlined]
                        assert changed == (["classes", "both"] if m in "ABC" else ["both"])
                sp.run(
                    [*split(cc), "-std=c11", "-O3", *flags, "-x", "c", "-", "-o", str(exe)],
                    input=(code + DRIVER.replace("WIDTH", str(bits))).encode(),
                    check=True,
                    cwd=work,
                    timeout=90,
                )
                totals.update(run_tests(exe, tests, bits, runner))
                totals["builds"] += 1
    return dict(totals)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--bits", type=int, choices=(32, 64), default=64)
    p.add_argument("--cc", default="cc")
    p.add_argument("--runner", default="")
    p.add_argument("--sanitize", action="store_true")
    p.add_argument("--width", action="store_true")
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    print(args.bits, validate(**vars(args)))
