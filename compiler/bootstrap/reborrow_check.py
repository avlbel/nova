"""B4 reborrow lifetime tests with observable earlier mutations."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from itertools import product
from pathlib import Path
import random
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
        return pair(bump(&mut x,j),&mut x,bump(&mut y,k),&y,i)
    }
    x[bump(&mut y,i)]=bump(&mut x,j)+peek(&x,k)
    return x[0]
}
fn bump(x:&mut Array<usize>,j:usize)->usize{
    let old=x[j]
    x[j]=old+1
    return old
}
fn peek(x:&Array<usize>,k:usize)->usize{return x[k]}
fn pair(a:usize,x:&mut Array<usize>,b:usize,y:&Array<usize>,i:usize)->usize{
    x[i]=a+b
    return x[i]+y[0]
}
fn repeat(x:&mut Array<usize>)->usize{
    var i:usize=0
    while i<x.len {
        let old=bump(&mut (x),i)
        if old>=peek(&(x),i) {return 1}
        i=i+1
    }
    return 0
}"""

DRIVER = (
    memory.DRIVER_HEAD
    + r"""
    size_t items[]={0,7,9};
    Array_0_usize table={.data=items,.len=2};
    if(fn_repeat(&table)||items[0]!=1||items[1]!=8||items[2]!=9) return 3;
"""
    + memory.DRIVER_BODY
)


def expected(n, m, i, j, k, flag):
    state = memory.DATA.copy()

    def at(pos, index, limit):
        if index >= limit:
            raise probe.Trap(pos, "index out of range")
        return index

    def add(a, b, pos):
        return probe.arithmetic("usize", "+", a, b, pos)

    def bump(start, limit, index):
        slot = start + at("10:13", index, limit)
        old = state[slot]
        state[slot] = add(old, 1, "11:10")
        return old

    try:
        a = bump(1, n, j)
        if flag:
            b = bump(5, m, k)
            val = add(a, b, "16:10")
            state[1 + at("16:5", i, n)] = val
            answer = add(val, state[5], "17:12")
        else:
            b = state[1 + at("14:48", k, n)]
            val = add(a, b, "6:23")
            dest = bump(5, m, i)
            state[1 + at("6:5", dest, n)] = val
            answer = state[1]
        observation = (0, f"{answer}\n".encode(), b"")
    except probe.Trap as exc:
        pos, why = exc.args
        observation = (-signal.SIGABRT, b"", f"{pos}: Nova trap: {why}\n".encode())
    return observation, memory.PACK.pack(*state)


def admission(exe, smoke):
    counts = Counter()
    digest = sha256()
    prefix = """fn poke(a:&mut Array<usize>)->usize{a[0]=1
return 0}
fn r(a:&Array<usize>)->usize{return a.len}
"""
    fun = "fn f(x:&mut Array<usize>,y:&mut Array<usize>,z:&Array<usize>)->usize{"
    middle = [
        "0",
        "x.len",
        "y[0]",
        "r(&x)",
        "r(&y)",
        "poke(&mut x)",
        "poke(&mut y)",
        "x[poke(&mut x)]",
        "x[poke(&mut y)]",
        "x[r(&x)]",
        "r(z)",
        "z[poke(&mut x)]",
    ]
    args = ["&x", "&y", "&z", "&mut x", "&mut y", "&mut z", "z"]
    if smoke:
        args = ["&x", "&mut x", "&mut y"]
        middle = middle[:2] + middle[5:7]

    def check(src):
        try:
            v.check(src)
            ok = True
        except v.Error:
            ok = False
        code = emit_check.compile_source(exe, src, ok)
        digest.update((src + "\0" + code + "\0").encode())
        counts[ok] += 1

    for a, b in product(["&", "&mut "], repeat=2):
        header = (
            f"fn g(a:{a}Array<usize>,n:usize,b:{b}Array<usize>)->usize{{return n}}\n"
        )
        for x, m, y in product(args, middle, args):
            check(prefix + header + fun + f"return g({x},{m},{y})}}")
    for item in [
        "x[poke(&mut x)]=0",
        "x[poke(&mut y)]=0",
        "x[0]=poke(&mut x)",
        "x[0]=x[poke(&mut x)]",
        "x[0]=x[poke(&mut y)]",
        "x[0]=poke(&mut (x))",
        "x[0]=poke(&mut z)",
        "x[0]=r(&mut x)",
        "x[0]=r(&x)",
        "x[0]=poke(&x)",
        "x[0]=poke(&mut x[0])",
        "x[0]=r(x)",
        "x[0]=poke(z)",
        "x[0]=poke(&mut z)",
        "x[0]=poke(&mut x.len)",
    ]:
        check(prefix + fun + item + "\nreturn 0}")
    for src in [
        "fn g(a:&mut Array<usize>,v:bool)->usize{return 0}\n"
        + fun
        + "return g(&mut x,false && x[0]==0)}",
        "fn g(a:&Array<usize>,v:bool)->usize{return 0}\n"
        + fun
        + "return g(&x,true || poke(&mut x)==0)}",
        "fn g(a:&Array<usize>,v:bool)->usize{return 0}\n"
        + fun
        + "return g(&x,true || x[0]==0)}",
        "fn g(a:&mut Array<usize>,v:usize)->usize{return v}\n"
        + fun
        + "return g(&mut x,x[poke(&mut y)])}",
        "fn g(a:&mut Array<usize>,v:usize)->usize{return v}\n"
        + fun
        + "return g(&mut x,y[poke(&mut y)])}",
        "fn g(a:&mut Array<i32>)->usize{return 0}\n" + fun + "return g(&mut x)}",
        "struct A{x:usize}\nstruct B{x:usize}\nfn g(a:&mut Array<A>)->usize{return 0}\nfn h(b:&mut Array<B>)->usize{return g(&mut b)}",
    ]:
        check(prefix + src)
    for src in [fun + "return poke(x)}", fun + "let p=&mut x\nreturn poke(p)}"]:
        v.check(prefix + src)
        emit_check.compile_source(exe, prefix + src, False)
    assert counts[True] and counts[False]
    print("reborrow shapes", dict(counts), digest.hexdigest(), flush=True)


def directed(root, exe, cc, san, smoke):
    raw = emit_check.compile_source(exe, SOURCE)
    assert raw == emit_check.compile_source(exe, SOURCE, cap=len(raw))
    emit_check.compile_source(exe, SOURCE, False, len(raw) - 1)
    emit_check.compile_source(
        exe, SOURCE.replace("bump(&mut y,k)", "bump(&mut x,k)"), False
    )
    units = []
    for i, program in enumerate((v.check(SOURCE), host.READER_PREAMBLE + raw)):
        unit = probe.build(root, cc, program + DRIVER, san)
        units.append(unit.rename(root / f"reborrow{i}"))
    offsets = [0, 1, 2, 3, probe.MAX]
    cases = list(product(range(5), range(4), offsets, offsets, offsets, range(2)))
    if smoke:
        cases = random.Random(437).sample(cases, 120) + [
            (4, 3, 0, 1, 2, 0),
            (0, 0, 0, 0, 0, 1),
            (4, 3, 0, 3, 1, 0),
        ]
    counts = Counter()
    changed = Counter()
    digest = sha256(SOURCE.encode())
    for case in cases:
        oracle = expected(*case)
        for unit in units:
            got = memory.observe(unit, root / "memory", case)
            assert got == oracle, (unit, case, got, oracle)
        counts[oracle[0][2].decode().strip() or "ok"] += 1
        if oracle[0][0]:
            changed[
                sum(
                    x != y
                    for x, y in zip(
                        memory.DATA, memory.PACK.unpack(oracle[1]), strict=True
                    )
                )
            ] += 1
        digest.update(repr((case, got)).encode())
    if not smoke:
        assert set(changed) >= {0, 1, 2}, changed
    print(
        "reborrow",
        cc,
        san,
        len(cases),
        dict(counts),
        dict(changed),
        digest.hexdigest(),
        flush=True,
    )


def coverage(root, exe, cc, san):
    from call_parts import call_module
    import order_check

    prior = root / "stores"
    host.build(prior, cc, san, stores=True)
    emit_check.compile_source(prior, SOURCE, False)
    for src in [order_check.program(), emit_check.program()]:
        old, _ = call_module(src, prior, readers=True, stores=True)
        new, code = call_module(src, exe, readers=True, stores=True)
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
        host.build(exe, args.cc, args.sanitize, reborrow=True)
        if not args.smoke:
            coverage(root, exe, args.cc, args.sanitize)
        admission(exe, args.smoke)
        directed(root, exe, args.cc, args.sanitize, args.smoke)
        print("reborrow ok")
