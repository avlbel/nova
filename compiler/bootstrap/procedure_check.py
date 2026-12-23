"""B4 procedures: first trap and stores through successive and nested calls."""

from argparse import ArgumentParser
from pathlib import Path
import resource
import signal
import tempfile

import arithmetic_check as probe
import arithmetic_host as host
import emit_check
import store_check as memory
import verify as v

SOURCE = """struct Item{v:usize}
fn run(x:&mut Array<usize>,y:&mut Array<usize>,i:usize,j:usize,k:usize,flag:bool)->usize{
    if flag {
        update(&mut x,i,y[j],y[k])
    } else {
        exchange(&mut x,i,j)
        exchange(&mut y,j,k)
    }
    return x.len
}
fn update(x:&mut Array<usize>,i:usize,a:usize,b:usize){
    if a==0 {return}
    x[i]=a
    x[i]=a+b
}
fn exchange(x:&mut Array<usize>,a:usize,b:usize){
    if a==b {return}
    let old=x[a]
    copy(&mut x,a,b)
    x[b]=old
}
fn copy(x:&mut Array<usize>,a:usize,b:usize){
    x[a]=x[b]
}
fn reverse(x:&mut Array<usize>){
    var i:usize=0
    while i<x.len/2 {
        let j=x.len-1-i
        exchange(&mut x,i,j)
        i=i+1
    }
    noop()
}
fn noop(){}"""

DRIVER = (
    memory.DRIVER_HEAD
    + r"""
    size_t items[]={0,7,9,13};
    Array_0_usize table={.data=items,.len=3};
    fn_reverse(&table);
    if(items[0]!=9 || items[1]!=7 || items[2]!=0 || items[3]!=13) return 3;
"""
    + memory.DRIVER_BODY
)


def expected(n, m, i, j, k, flag):
    state = memory.DATA.copy()

    def at(pos, index, limit):
        if index >= limit:
            raise probe.Trap(pos, "index out of range")
        return index

    def exchange(start, limit, a, b):
        if a != b:
            x = start + at("18:13", a, limit)
            y = start + at("23:10", b, limit)
            state[x], state[y] = state[y], state[x]

    try:
        if flag:
            a = state[5 + at("4:25", j, m)]
            b = state[5 + at("4:30", k, m)]
            if a:
                slot = 1 + at("13:5", i, n)
                state[slot] = a
                state[slot] = probe.arithmetic("usize", "+", a, b, "14:10")
        else:
            exchange(1, n, i, j)
            exchange(5, m, j, k)
        observation = (0, f"{n}\n".encode(), b"")
    except probe.Trap as exc:
        pos, why = exc.args
        observation = (-signal.SIGABRT, b"", f"{pos}: Nova trap: {why}\n".encode())
    return observation, memory.PACK.pack(*state)


def admission(exe):
    prefix = "fn f(n:usize){}\nfn value()->usize{return 0}\n"
    cases = [
        "fn g(){f(0)}",
        "fn g(){return}",
        "fn g(){f(1)\nreturn}",
        "fn g(b:bool){if b {return}\nf(0)}",
        "fn g(b:bool)->usize{if b {f(0)}\nreturn 1}",
        "fn g(b:bool){while b {f(value())\nbreak}}",
    ]
    for s in cases:
        v.check(prefix + s)
        emit_check.compile_source(exe, prefix + s)
    for s in [
        "fn g(){let x=f(0)}",
        "fn g(){var x=f(0)}",
        "fn g(){f(f(1))}",
        "fn g(){if f(0){return}}",
        "fn g(){return 1}",
        "fn g()->usize{return f(0)}",
        "fn g()->usize{return}",
        "fn g(){g()}",
        "fn g(){f()}",
        "fn g(){f(true)}",
        "fn g(){f(1,2)}",
        "fn g(){f(0)\ng()}",
        "fn g(){if false {g()}}",
        "fn g(){f(0)+1}",
        "fn g(){f(1+f(0))}",
        "fn g(){f(value(f(0)))}",
        "fn g(){if f(0)==f(1){return}}",
        "fn g(){let v:usize=f(1)}",
        "fn g(){if !f(1){return}}",
        "fn g(){let x=missing()}",
        "fn g(){missing()}",
        "fn g(){let x=f(1).len}",
        "fn g(){f(1)[0]=1}",
        "fn g(){f(1)\nlet bad=0\nf(bad)}",
        "fn g(){let x=0\nx()}",
        "fn g(x:&Array<usize>){p(&mut x)}\nfn p(a:&mut Array<usize>){}",
        "fn g(x:&mut Array<usize>){p(&mut x,x.len)}\nfn p(a:&mut Array<usize>,n:usize){}",
    ]:
        emit_check.compile_source(exe, prefix + s, False)
    v.check(prefix + "fn g(){value()}")
    emit_check.compile_source(exe, prefix + "fn g(){value()}", False)
    print("procedure admission ok", flush=True)


def directed(root, exe, cc, san, smoke):
    raw = emit_check.compile_source(exe, SOURCE)
    assert raw == emit_check.compile_source(exe, SOURCE, cap=len(raw))
    emit_check.compile_source(exe, SOURCE, False, len(raw) - 1)
    memory.check_mapped(
        root, cc, san, smoke, "procedures", SOURCE, DRIVER, expected, raw
    )


def coverage(root, exe, cc, san):
    from call_parts import call_module
    import order_check

    prior = root / "reborrow"
    host.build(prior, cc, san, reborrow=True)
    emit_check.compile_source(prior, SOURCE, False)
    for src in [order_check.program(), emit_check.program()]:
        old, _ = call_module(src, prior, readers=True, stores=True)
        new, code = call_module(src, exe, readers=True, stores=True, procedures=True)
        assert old.keys() <= new.keys()
        print(
            "coverage",
            len(old),
            len(new),
            len(code),
            *sorted(new.keys() - old.keys()),
            flush=True,
        )


if __name__ == "__main__":
    opt = ArgumentParser()
    opt.add_argument("--cc", choices=["gcc", "clang"], default="gcc")
    opt.add_argument("--sanitize", action="store_true")
    opt.add_argument("--smoke", action="store_true")
    args = opt.parse_args()
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        exe = root / "emit"
        host.build(exe, args.cc, args.sanitize, procedures=True)
        if not args.smoke:
            coverage(root, exe, args.cc, args.sanitize)
        admission(exe)
        directed(root, exe, args.cc, args.sanitize, args.smoke)
        print("procedures ok")
