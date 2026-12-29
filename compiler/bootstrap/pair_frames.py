"""Observe frame lifetime in two-owner B4 libraries on Linux x86-64."""
from argparse import ArgumentParser
from collections import Counter
from itertools import product
import os
from pathlib import Path
import resource
import signal
import subprocess as sp
from tempfile import TemporaryDirectory

import owner_exec as owner
from pair_values import build, sources


PROGRAM = b"""fn stamp(v:usize)->usize { return v }
fn run(mode:usize)->usize {
    var i:usize=0
    var total:usize=0
    while i<2 {
        i=i+1
        var a=Array<usize>()
        a.push(i)
        if mode==1 { return stamp(a[0]+10) }
        if mode==2 { continue }
        if mode==3 { break }
        var b=Array<usize>()
        b.push(i+4)
        if mode==4 { return stamp(a[0]*10+b[0]) }
        if mode==5 { continue }
        if mode==6 { break }
        var j:usize=0
        loop {
            j=j+1
            if j==1 { continue }
            total=total+stamp(a[0]+b[0])
            if mode==7 { return stamp(total+100) }
            break
        }
        total=total+stamp(a[0]*b[0])
        if mode==8 { return stamp(a[0]/(mode-8)) }
    }
    return total+i
}
fn finish(mode:usize) {
    var a=Array<usize>()
    a.push(3)
    if mode==9 { return }
    var b=Array<usize>()
    b.push(a[0])
    if mode==10 { return }
}
"""

# Every call starts with empty lanes, including the second call in the same process.
# Ignore retained backing storage. The placement of Python and IR lanes can differ.
DRIVER = rb"""
int main(int argc, char **argv) {
    if (argc != 2 || setvbuf(stdout, NULL, _IONBF, 0) != 0) return 80;
    size_t mode = strtoul(argv[1], NULL, 10);
    for (int repeat = 0; repeat < 2; ++repeat) {
        size_t result = 0;
        if (mode < 9) result = fn_run(mode);
        else fn_finish(mode);
        size_t n = sizeof lanes_Array_0_usize / sizeof *lanes_Array_0_usize;
        for (size_t j = 0; j < n; ++j) {
            if (lanes_Array_0_usize[j].depth || lanes_Array_0_usize[j].top) return 81;
        }
        printf("=%zu\n", result);
    }
    return 0;
}
"""

# Instrument a second copy of the B4 unit only. '+' and '-' follow the actual
# operation. Each 'v' records entry to stamp after evaluation of its argument.
TRACE = rb"""
static NFrame record_open(NStack *s) {
    if (s->depth || s->top || !s->data || s->capacity != NOVA_CAP) exit(82);
    NFrame f = enter_frame(s);
    if (f.stack != s || f.mark || f.level != 1 || s->depth != 1) exit(83);
    printf("+%td ", s - lanes_Array_0_usize);
    return f;
}
static void record_close(NFrame *f) {
    NStack *s = f->stack;
    if (!s || s->depth != 1 || s->top != 1) exit(84);
    leave_frame(f);
    if (f->stack || s->depth || s->top) exit(85);
    printf("-%td ", s - lanes_Array_0_usize);
}
#define enter_frame record_open
#define leave_frame record_close
"""

# The expected trace is independent of the C source. The loop adds the sum
# and product of (1,5), then (2,6), and returns this total plus two.
# Modes 1..3 leave before the second declaration, 4..6 after it.
CASES = {
    0: (33, "+0 +1 v6 v5 -1 -0 +0 +1 v8 v12 -1 -0 "),
    1: (11, "+0 v11 -0 "),
    2: (2, "+0 -0 +0 -0 "),
    3: (1, "+0 -0 "),
    4: (15, "+0 +1 v15 -1 -0 "),
    5: (2, "+0 +1 -1 -0 +0 +1 -1 -0 "),
    6: (1, "+0 +1 -1 -0 "),
    7: (106, "+0 +1 v6 v106 -1 -0 "),
    8: (None, "+0 +1 v6 v5 "),  # Error inside return before stamp or any release.
    9: (0, "+2 -2 "),
    10: (0, "+2 +3 -3 -2 "),
    11: (0, "+2 +3 -3 -2 "),  # Fall through to the end of the function.
}


def once(code, old, new):
    assert code.count(old) == 1, old
    return code.replace(old, new)


def instrument(code):
    lanes = b"static NStack lanes_Array_0_usize[4];"
    code = once(code, lanes, lanes + TRACE)
    # The stamp argument is the first parameter of the first function.
    entry = b"size_t fn_stamp(size_t v3) {"
    return once(code, entry, entry + rb' printf("v%zu ", v3);')


def expected(mode, trace):
    result, events = CASES[mode]
    prefix = events.encode() if trace else b""
    if result is None:
        return -signal.SIGABRT, prefix, b"26:35: Nova trap: zero divisor\n"
    return 0, (prefix + f"={result}\n".encode()) * 2, b""


def check(root, kits):
    units = sources(root, kits, "frames", PROGRAM)
    traced = instrument(units["b4"])
    # Both mutations hit the bare return in finish, never the ordinary exit.
    a = b"leave_frame(&owner.frame);\n"
    b = b"leave_frame(&owner2.frame);\n"
    lost = once(traced, b + a + b"return;", a + b"return;")
    swapped = once(traced, b + a + b"return;", a + b + b"return;")
    # Only the second actual allocation in reserve_stack fails. Earlier calls
    # that reuse the same lane return before reaching this expression.
    failure = once(traced, b"backing = mmap(",
                   b"static unsigned calls;\n    backing = ++calls == 2 ? MAP_FAILED : mmap(")
    env = dict(os.environ, ASAN_OPTIONS="detect_leaks=1:halt_on_error=1",
               UBSAN_OPTIONS="halt_on_error=1")
    counts = Counter()
    for cc, static, san in product(owner.CC, (0, 1), (0, 1)):
        def compile_unit(code):
            counts["builds"] += 1
            return build(root, code + DRIVER, cc, static, san, 1)

        def run(app, name, mode, want):
            p = sp.run([app, str(mode)], capture_output=True, timeout=10, env=env)
            got = p.returncode, p.stdout, p.stderr
            assert got == want, (cc, static, san, name, mode, got, want)
            counts[name] += 1

        for variant, unit in (*units.items(), ("trace", traced)):
            exe = compile_unit(unit)
            for mode in CASES:
                run(exe, variant, mode, expected(mode, variant == "trace"))

        run(compile_unit(lost), "lost", 10, (81, b"+2 +3 -2 ", b""))
        # Balance alone misses this mutation, so require a different trace.
        wrong = 0, b"+2 +3 -2 -3 =0\n" * 2, b""
        assert wrong != expected(10, True)
        run(compile_unit(swapped), "swapped", 10, wrong)
        if not static:
            exe = compile_unit(failure)
            for mode in (1, 9):
                run(exe, "reuse", mode, expected(mode, True))
            for mode, start, site in ((4, b"+0 ", "12:9"), (10, b"+2 ", "34:5")):
                msg = f"{site}: Nova trap: stack reservation failed\n".encode()
                run(exe, "second mmap", mode, (-signal.SIGABRT, start, msg))
        print("checked", cc, "static", static, "san", san, flush=True)
    for mode in CASES:
        print("trace", mode, *CASES[mode][:1], CASES[mode][1].rstrip())
    print("verified", dict(sorted(counts.items())), flush=True)


if __name__ == "__main__":
    opt = ArgumentParser(description=__doc__)
    opt.add_argument("owner_gcc", type=Path, metavar="OWNER_GCC")
    opt.add_argument("owner_clang", type=Path, metavar="OWNER_CLANG")
    args = opt.parse_args()
    if not __debug__:
        opt.error("keep assertions enabled")
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    with TemporaryDirectory() as work:
        check(Path(work), (args.owner_gcc.resolve(), args.owner_clang.resolve()))
