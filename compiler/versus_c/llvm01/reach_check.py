"""Cross the reached ownership paths with frame, value and first-error checks."""

import argparse
import os
from pathlib import Path
import signal
import subprocess as sp
from tempfile import TemporaryDirectory

from verify import cc_flags, optimize
from nova01 import Compiler
from test_reachable_moves01 import EARLY, LIMIT

SOURCE = (
    EARLY
    + LIMIT
    + """fn take(x: Array<i32>) -> i32 { return x[0] }
fn consumes(flag: bool, v: i32) -> i32 {
    var a=Array<i32>()
    a.push(v)
    if flag { return take(a) }
    return take(a) + 1
}
fn produce(flag: bool, v: i32) -> Array<i32> {
    var a=Array<i32>()
    a.push(v)
    if flag { return a }
    a[0] = v+1
    return a
}
fn pool(flag: bool) -> bool {
    var p=Pool<i32>()
    let h=p.insert(5)
    if flag { let q=p
        return q.has(h) }
    return p.remove(h)
}
fn exclusive(flag: bool) -> i32 {
    var a=Array<i32>()
    a.push(9)
    let r=&mut a
    if flag { let b=r
        return b[0] }
    r[0]=5
    return r[0]
}
fn cycle(skip: bool, leave: bool) -> i32 {
    var i=0
    loop {
        var a=Array<i32>()
        a.push(i)
        i=i+1
        if skip && i<4 { let b=a
            continue }
        if leave { let c=a
            break }
        return a[0]
    }
    return 17
}
fn fault(flag: bool) -> i32 {
    var a=Array<i32>()
    a.push(1)
    if flag { let b=a
        return b[1] }
    a.push(2)
    a.push(3)
    return a[9]
}
"""
)

# NOVA_CAP=1 leaves no room for a nested allocation on the first stack.
HARNESS = """
#include <assert.h>
#define FREE(lanes) do { \\
    for(size_t j=0;j<sizeof(lanes)/sizeof(NStack);j++) \\
        assert(!lanes[j].depth && !lanes[j].top); \\
} while(0)
int main(int argc,char **argv) {
    if (argc==2) return fn_fault(argv[1][0]=='1');
    for (int i=0;i<100;i++) for (int x=0;x<2;x++) {
        assert(fn_limited(x,0)==(x?11:17));
        assert(fn_limited(x,1)==(x?11:13));
        if (NOVA_CAP>1 || x) assert(fn_read(x)==(x?7:5));
        assert(fn_consumes(x,i)==i+!x);
        Array_0_i32 v = fn_produce(x,i);
        assert(v.len==1 && v.data[0]==i+!x);
        leave_frame(&v.frame);
        assert(fn_pool(x));
        assert(fn_exclusive(x)==(x?9:5));
        assert(fn_cycle(x,0)==(x?3:0));
        assert(fn_cycle(x,1)==17);
        FREE(lanes_Array_0_i32);
        FREE(lanes_Pool_0_i32);
    }
    return 0;
}
"""


def fail_at(needle, reason, source=SOURCE):
    lines = source.splitlines()
    (number,) = [i for i, line in enumerate(lines, 1) if needle in line]
    column = lines[number - 1].index(needle) + 1
    return f"{number}:{column}: Nova trap: {reason}\n".encode()


def check(tmp, code, cc, cap, static, sanitize, harness, errors):
    exe = tmp / "app"
    flags = ["-std=c11", "-O2", f"-DNOVA_CAP={cap}", *cc_flags(cc, sanitize)]
    if static:
        flags.append("-DNOVA_STATIC_STACKS")
    sp.run(
        [cc, *flags, "-x", "c", "-", "-o", exe],
        input=(code + harness).encode(),
        check=True,
        cwd=tmp,
        timeout=60,
    )
    if sanitize:
        symbols = sp.check_output(["nm", exe])
        assert b"__asan_" in symbols and b"__ubsan_" in symbols
    for args, err in (([], b""), *errors(cap)):
        proc = sp.run(
            [exe, *args],
            cwd=tmp,
            capture_output=True,
            timeout=10,
            env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"),
        )
        assert (proc.returncode, proc.stdout, proc.stderr) == (
            -signal.SIGABRT if err else 0,
            b"",
            err,
        ), (flags, cc, args, proc.returncode, proc.stdout, proc.stderr, err)


def errors(cap):
    return (
        (["1"], fail_at("b[1]", "index out of range")),
        (["0"], fail_at(f"a.push({cap + 1})", "stack capacity")),
    )


def main(source=SOURCE, harness=HARNESS, failures=errors):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sanitize", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    with TemporaryDirectory() as work:
        for name, compiler in (
            ("C11", Compiler(source, compact=True)),
            ("IR", optimize(source, compact=True)[0]),
        ):
            code = compiler.build(True)
            for cc in ("gcc", "clang"):
                for cap in (1, 2):
                    for static in (False, True):
                        check(
                            Path(work),
                            code,
                            cc,
                            cap,
                            static,
                            args.sanitize,
                            harness,
                            failures,
                        )
                print(
                    name,
                    cc,
                    "4 builds",
                    "ASan UBSan" if args.sanitize else "ordinary",
                    flush=True,
                )


if __name__ == "__main__":
    main()
