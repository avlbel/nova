"""B4 shared array calls: admission, exact first traps and immutable storage."""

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
import readers_check
import verify as v


def admission(exe, smoke):
    counts = Counter()
    digest = sha256()
    types = ["i32", "usize", "bool", "Item", "Other"]
    if smoke:
        types = types[-2:]
    for actual, formal, arg in product(
        types,
        types,
        [
            "a",
            "(a)",
            "&a",
            "(&a)",
            "&(a)",
            "(&((a)))",
            "&mut a",
            "a[0]",
            "&a[0]",
            "a.len",
            "&a.len",
            "0",
            "b",
            "&b",
            "missing",
            "&missing",
            "&n",
            "copy(&a)",
            "a,a",
            "",
            "-a",
            "&(&a)",
            "true",
            "&(n+1)",
        ],
    ):
        src = f"""struct Item{{x:usize}}
struct Other{{x:usize}}
fn use(a:&Array<{actual}>,b:&Array<usize>,n:usize)->usize{{return copy({arg})}}
fn copy(x:&Array<{formal}>)->usize{{return x.len}}"""
        try:
            v.check(src)
            ok = True
        except v.Error:
            ok = False
        code = emit_check.compile_source(exe, src, ok)
        digest.update((src + "\0" + code + "\0").encode())
        counts[ok] += 1
    assert counts[True] and counts[False]
    prefix = "fn get(xs:&Array<usize>)->usize{return xs.len}\n"
    for expr in [
        "&a",
        "a",
        "&a + 1",
        "(&a)==(&a)",
        "get(&a)+(&a)",
        "get(a[0])",
        "get(&a[0])",
        "get(&mut a)",
        "get(get(a))",
        "get(a)==0",
        "-(&a)",
    ]:
        src = prefix + f"fn f(a:&Array<usize>)->usize{{return {expr}}}"
        try:
            v.check(src)
        except v.Error:
            pass
        else:
            raise AssertionError(src)
        emit_check.compile_source(exe, src, False)
    for invalid in [
        "fn f(a:&Array<usize>)->usize{return f(&a)}",
        "fn f(a:&Array<usize>)->bool{return false && g(a)}\nfn g(a:&Array<usize>)->bool{return f(a)}",
        "fn f(a:&Array<usize>)->usize{a[0]=1\nreturn get(a)}",
        "fn f(a:&Array<usize>)->usize{return v(&a)}\nfn v(n:usize)->usize{return n}",
        "fn f(a:&Array<usize>)->usize{return a[&a]}",
    ]:
        emit_check.compile_source(exe, prefix + invalid, False)
    for outside in [
        "fn f(a:&Array<usize>)->usize{let b=&a\nreturn get(b)}",
        "fn f(a:&mut Array<usize>)->usize{return get(&a)}",
    ]:
        v.check(prefix + outside)
        emit_check.compile_source(exe, prefix + outside, False)
    print("shared shapes", dict(counts), digest.hexdigest(), flush=True)


SOURCE = """struct Item { key:usize
flag:bool }
fn read(items:&Array<Item>,order:&Array<usize>,again:&Array<usize>,a:usize,b:usize,skip:bool)->usize{
    if skip && (a>=order.len || !live(&items,@order[a])) {return 1}
    return pick(&items,index(&order,a),again,b)
}
fn index(order:&Array<usize>,a:usize)->usize{return @order[a]}
fn live(items:&Array<Item>,i:usize)->bool{return @items[i].flag}
fn pick(xs:&Array<Item>,i:usize,order:&Array<usize>,j:usize)->usize{
    let y=@order[j]
    return add(xs,&xs,i,y)
}
fn add(a:&Array<Item>,b:&Array<Item>,i:usize,j:usize)->usize{
    let x=@a[i].key
    let y=@b[j].key
    return @x+y
}
fn checked(xs:&Array<i32>,f:&Array<bool>,j:usize)->i32{
    return step(f,j,&xs)
}
fn step(mask:&Array<bool>,j:usize,x:&Array<i32>)->i32{
    if mask[j] {return x[j]}
    return 0
}"""


def expected(sites, n, m, a, b, skip):
    def at(site, idx, values, length):
        if idx >= length:
            raise probe.Trap(sites[site], "index out of range")
        return values[idx]

    try:
        index = readers_check.ORDER
        items = readers_check.VALUES
        if skip and (a >= m or not at(2, at(0, a, index, m), items, n)[1]):
            value = 1
        else:
            i = at(1, a, index, m)
            j = at(3, b, index, m)
            x = at(4, i, items, n)[0]
            y = at(5, j, items, n)[0]
            value = probe.arithmetic("usize", "+", x, y, sites[6])
        return 0, f"{value}\n".encode(), b""
    except probe.Trap as exc:
        at_site, why = exc.args
        return -signal.SIGABRT, b"", f"{at_site}: Nova trap: {why}\n".encode()


def directed(root, exe, cc, san, smoke):
    lines = []
    sites = []
    for row, text in enumerate(SOURCE.splitlines(), 1):
        while "@" in text:
            sites.append(f"{row}:{text.index('@') + 1}")
            text = text.replace("@", "", 1)
        lines.append(text)
    src = "\n".join(lines)
    old = v.check(src)
    raw = emit_check.compile_source(exe, src)
    assert emit_check.compile_source(exe, src, cap=len(raw)) == raw
    emit_check.compile_source(exe, src, False, len(raw) - 1)
    emit_check.compile_source(
        exe, src + "\nfn bad(a:&Array<i32>)->usize{return index(&a,0)}", False
    )
    units = []
    for i, program in enumerate((old, host.READER_PREAMBLE + raw)):
        unit = probe.build(root, cc, program + readers_check.DRIVER, san)
        units.append(unit.rename(root / f"forward{i}"))
    offsets = [0, 1, 2, 3, 4, 5, 6, probe.MAX]
    cases = list(product(range(5), range(7), offsets, offsets, range(2)))
    if smoke:
        cases = random.Random(3847).sample(cases, 100)
    digest = sha256(src.encode())
    counts = Counter()
    for inputs in cases:
        args = list(map(str, inputs))
        oracle = expected(sites, *inputs)
        for binary in units:
            got = probe.observe(binary, args)
            assert got == oracle, (binary, inputs, oracle, got)
        counts[oracle[2].decode().strip() or "ok"] += 1
        digest.update(repr((args, got)).encode())
    if not smoke:
        actual = {s.split(": Nova")[0] for s in counts if s != "ok"}
        assert actual == set(sites[1:]), (sites, counts)
    print("shared", cc, san, len(cases), dict(counts), digest.hexdigest(), flush=True)


def order(root, exe, cc, san):
    src = """fn run(xs:&Array<usize>,a:usize,b:usize)->usize{
    return pick(&xs,xs[a],xs,xs[b])
}
fn pick(xs:&Array<usize>,x:usize,ys:&Array<usize>,y:usize)->usize{
    return xs[x]+ys[y]
}
"""
    main = r"""
int main(int argc,char **argv){
    size_t data[]={0,2};
    Array_0_usize xs={.len=2,.data=data};
    return fn_run(&xs,strtoull(argv[1],0,10),strtoull(argv[2],0,10))!=0 || argc!=3;
}
"""
    raw = emit_check.compile_source(exe, src)
    for code in (v.check(src), host.READER_PREAMBLE + raw):
        unit = probe.build(root, cc, code + main, san)
        for a, b in product([0, 1, 2, probe.MAX], repeat=2):
            pos = (
                "2:21"
                if a >= 2
                else "2:30"
                if b >= 2
                else "5:12"
                if a
                else "5:18"
                if b
                else None
            )
            oracle = (
                (0, b"", b"")
                if pos is None
                else (
                    -signal.SIGABRT,
                    b"",
                    f"{pos}: Nova trap: index out of range\n".encode(),
                )
            )
            got = probe.observe(unit, [str(a), str(b)])
            assert got == oracle, (a, b, got, oracle)
    print("order 16", flush=True)


def coverage(root, exe, cc, san):
    from call_parts import call_module
    import order_check

    prior = root / "readers"
    host.build(prior, cc, san, readers=True)
    emit_check.compile_source(prior, SOURCE.replace("@", ""), False)
    for src in [order_check.program(), emit_check.program()]:
        old, _ = call_module(src, prior, readers=True)
        new, code = call_module(src, exe, readers=True)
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
        host.build(exe, args.cc, args.sanitize, forward=True)
        if not args.smoke:
            coverage(root, exe, args.cc, args.sanitize)
        order(root, exe, args.cc, args.sanitize)
        admission(exe, args.smoke)
        directed(root, exe, args.cc, args.sanitize, args.smoke)
        print("shared ok")
