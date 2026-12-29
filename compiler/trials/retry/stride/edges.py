"""Reversed and sparse loads. Compare independent outcomes, exact traps and route markers."""
from collections import Counter
import os
from pathlib import Path
import re
import resource
import signal
import subprocess as sp
from tempfile import TemporaryDirectory

from stride import emit
from forge import CHECK_ENV, FAST, SAN

MAX = 2**64 - 1
LAYOUTS = ((3,2,1), (3,1,2), (5,0,3))
PROGRAM = """struct R {
    a: usize
    b: usize
    c: usize
}
fn start(initial: usize) -> R {
    let a: usize = 42 / initial
    return R { a: a, b: initial, c: 0 }
}
fn step(r: R, left: usize, right: usize) -> R {
    var y = r
    y.a = y.a / left
    y.b = y.b + right
    y.c = y.c + 1
    return y
}
fn scan(initial: usize, count: usize, events: &Array<usize>) -> R {
    var state = start(initial)
    var i: usize = 0
    while i < count {
        let x = events[FIRST]
        let y = events[SECOND]
        state = step(state, x, y)
        i = i + 1
    }
    return state
}
"""

DRIVER = r"""
#include <string.h>
_Static_assert(sizeof(size_t)==8 && sizeof(unsigned long)==8, "LP64");
int main(int argc, char **argv) {
    if (argc < 3) return 80;
    size_t initial = strtoul(argv[1],0,10), count = strtoul(argv[2],0,10);
    size_t n = (size_t)argc-3;
    size_t words[n ? n : 1], saved[n ? n : 1];
    for (size_t i = 0; i < n; ++i) saved[i] = words[i] = strtoul(argv[3+i],0,10);
    Array_0_usize data = {.len=n, .data=n ? words : NULL};
    S_R result = fn_scan(initial, count, &data);
    if (data.len != n || data.data != (n ? words : NULL) || data.frame.stack) return 81;
    if (memcmp(words,saved,n*sizeof(size_t))) return 82;
    printf("%zu %zu %zu\n", result.f_a, result.f_b, result.f_c);
    return 0;
}
"""


def program(k, x, y):
    def index(offset):
        return f"{k} * i" + (f" + {offset}" if offset else "")
    return PROGRAM.replace("FIRST",index(x)).replace("SECOND",index(y))


def cases(k, x, y):
    def group(left,right):
        items = [9]*k
        items[x],items[y] = left,right
        return tuple(items)
    words = group(2,7) + group(3,10) + group(1,2)
    yield 1,0,()
    yield 2,0,words
    yield 0,0,()
    yield 0,1,()
    yield 0,1,words[:k]
    for n in range(2*k+2):
        yield 1,2,words[:n]
    yield 1,3,words
    yield MAX,1,group(1,0)
    # A full first group can trap before the missing group is inspected.
    for bad in (group(0,MAX), group(1,MAX)):
        yield 1,1,bad
        yield 1,2,bad
        yield 1,2,words[:k]+bad
        yield 1,3,words[:k]+bad
    yield 1,MAX,()
    yield 1,MAX,words
    yield 0,MAX,()
    # Multiplication in the guard would wrap to a small value.
    yield 1,MAX//k+1,words[:k]
    yield 1,MAX//k+1,group(0,MAX)


def oracle(layout, initial, count, words):
    def trap(place, error):
        return -signal.SIGABRT, b"", f"{place}: Nova trap: {error}\n".encode()

    if not initial:
        return trap("7:20","zero divisor")
    k,x,y = layout
    a,b,c = 42//initial, initial, 0
    for i in range(count):
        j = i*k
        if j+x >= len(words):
            return trap("21:17","index out of range")
        if j+y >= len(words):
            return trap("22:17","index out of range")
        left,right = words[j+x],words[j+y]
        if not left:
            return trap("12:11","zero divisor")
        a //= left
        b += right
        if b > MAX:
            return trap("13:11","overflow")
        c += 1
    return 0, f"{a} {b} {c}\n".encode(), b""


def marked(code):
    # Mark the actual start call inside each path, including executions that abort.
    head = re.compile(r"^(?:static )?S_R (fn_scan|stride_slow_scan)\(")
    site = re.compile(r"^S_R t\d+ = fn_start\(")
    names = {"fn_scan":"F", "stride_slow_scan":"S"}
    found, result, name = [], [], None
    for line in code.splitlines(keepends=True):
        if m := head.match(line):
            name = m[1]
        if site.match(line):
            found.append(name)
            result.append(f'putchar(\'{names[name]}\'); fflush(stdout);\n')
        result.append(line)
    assert sorted(found) == sorted(names)
    return "".join(result)


def compile_one(root, text, cc, san):
    (root/"test.c").write_text(text+DRIVER)
    flags = list(SAN if san else FAST)
    if san and cc=="clang" and os.getenv("CLANG_SAN_RESOURCE"):
        flags += ["-resource-dir",os.environ["CLANG_SAN_RESOURCE"]]
    sp.run([cc,"-std=c11",*flags,"-c","test.c"],cwd=root,check=True)
    if san:
        symbols = sp.check_output(["nm","-u","test.o"],cwd=root)
        assert b"__asan_report_" in symbols and b"__ubsan_handle_" in symbols
        flags.append("-no-pie")
    sp.run([cc,*flags,"test.o","-o","run"],cwd=root,check=True)


def check(root, layout, mode, cc, san):
    text = program(*layout)
    original,_ = emit(text,"scan",mode,guard=False)
    guarded,plan = emit(text,"scan",mode,guard=True)
    assert plan and guarded != original and "stride_slow_scan" not in original
    output = Counter()
    for variant,code in (("original",original), ("guarded",guarded), ("trace",marked(guarded))):
        compile_one(root,code,cc,san)
        for initial,count,words in cases(*layout):
            status,out,err = oracle(layout,initial,count,words)
            if variant=="trace":
                # Unbounded arithmetic, including at the machine limit.
                marker = b"F" if count*layout[0] <= len(words) else b"S"
                out = marker+out
                output[marker.decode()+("-trap" if status else "-ok")] += 1
            args = initial,count,*words
            p = sp.run([root/"run",*map(str,args)], cwd=root, env=CHECK_ENV,
                       capture_output=True, timeout=10)
            got = p.returncode,p.stdout,p.stderr
            assert got == (status,out,err), (layout,mode,cc,san,variant,args,got,(status,out,err))
    assert min(output["F-ok"],output["F-trap"],output["S-trap"]) > 0
    assert (output["S-ok"]>0) == (max(layout[1:])<layout[0]-1)
    return [output[k] for k in ("F-ok","F-trap","S-ok","S-trap")]


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    print("stride first second mode cc build fast_ok fast_trap slow_ok slow_trap")
    with TemporaryDirectory() as work:
        for layout in LAYOUTS:
            for mode in ("stock","carry","targeted"):
                for cc in ("gcc","clang"):
                    for san in (False,True):
                        result = check(Path(work),layout,mode,cc,san)
                        print(*layout,mode,cc,"ASan+UBSan" if san else "O3",*result,flush=True)
