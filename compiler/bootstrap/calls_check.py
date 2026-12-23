"""B4 direct calls: forward edges, arity, first traps and source-order execution."""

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
import arithmetic_nested as nested
import emit_check
import verify as v


def corpus(smoke):
    for name, args, tail in product(
        ["f", "missing", "use", "push", "p"] if not smoke else ["f", "use"],
        [
            "",
            "a",
            "b",
            "a,b",
            "b,a",
            "a,a",
            "3,2",
            "b,f(a,b)",
            "f(a,b),b",
            "(a),b",
            "missing,b",
            "a,b,a",
        ],
        ["", " + a", " > 0", " + f(a,b)", " + b"] if not smoke else ["", " + b"],
    ):
        yield f"""fn use(a:i32,b:usize)->i32{{return {name}({args}){tail}}}
fn f(a:i32,b:usize)->i32{{return a-1}}"""
    for arg in [
        "x",
        "z()",
        "z(x)",
        "inc(x)",
        "inc(inc(x))",
        "inc(x)(x)",
        "(inc)(x)",
        "inc(inc)",
        "inc(z())",
        "inc",
        "mix(x,x)",
        "mix(inc(x),mix(x,x))",
    ]:
        yield f"""fn use(x:i32,inc:i32)->i32{{return {arg}}}
fn mix(x:i32,y:i32)->i32{{return x-y}}
fn inc(x:i32)->i32{{return x+1}}
fn z()->i32{{return 0}}"""
    yield "fn f()->i32{return f()}"
    yield "fn f()->bool{return false && g()}\nfn g()->bool{return f()}"
    yield "fn f()->i32{return 0}\nfn bad()->i32{return bad()}"
    yield "fn f()->bool{if true{return true}\nreturn f()}"
    yield 'fn name(s:String)->bool{return view(s)}\nfn view(s:String)->bool{return s=="text"}'
    yield "fn g(x:i32)->i32{return x}\nfn f()->i32{var x=2\nx=g(x+1)\nreturn g(x)}"
    yield "fn f()->i32{return g()}\nfn g(){}"
    yield "fn f(x:i32)->i32{let g=1\nreturn g(g)}\nfn g(n:i32)->i32{return n*2}"


def admission(exe, smoke):
    counts = Counter()
    digest = sha256()
    for doc in dict.fromkeys(corpus(smoke)):
        try:
            v.check(doc)
            ok = True
        except v.Error:
            ok = False
        code = emit_check.compile_source(exe, doc, ok)
        counts[ok] += 1
        digest.update((doc + "\0" + code + "\0").encode())
    assert counts[True] and counts[False]
    print("call shapes", dict(counts), digest.hexdigest(), flush=True)


def boundaries(root, exe, cc, san):
    def wide(n):
        params = ",".join(f"a{i}:usize" for i in range(n))
        args = ",".join(str(i) for i in range(n))
        return f"fn f()->usize{{return g({args})}}\nfn g({params})->usize{{return a{n - 1}-a0}}"

    def deep(n):
        return (
            "fn f()->usize{return "
            + "g(" * n
            + "1"
            + ")" * n
            + "}\nfn g(a:usize)->usize{return a+1}"
        )

    def chain(n, cycle):
        return (
            "\n".join(f"fn z{i}()->i32{{return z{i + 1}()}}" for i in range(n))
            + f"\nfn z{n}()->i32{{return "
            + ("z0()" if cycle else "25")
            + "}"
        )

    other = """struct P{x:i32}
fn use(x:i32)->i32{
    let p=P{x:x}
    let q=shift(shift(p))
    return q.x
}
fn shift(p:P)->P{return P{x:p.x+1}}
fn length(s:String)->bool{return eq(s,s)}
fn eq(a:String,b:String)->bool{return a==b}
"""
    for source, body in [
        (wide(64), "fn_f()!=63"),
        (deep(127), "fn_f()!=128"),
        (other, 'fn_use(3)!=5 || !fn_length((NString){(const uint8_t *)"abc",3})'),
    ]:
        v.check(source)
        code = emit_check.compile_source(exe, source)
        emit_check.compile_source(exe, source, False, len(code) - 1)
        assert emit_check.compile_source(exe, source, True, len(code)) == code
        unit = host.PREAMBLE + code + f"\nint main(void){{return {body};}}\n"
        assert probe.observe(probe.build(root, cc, unit, san), []) == (0, b"", b"")
    for doc in [wide(65), deep(128)]:
        v.check(doc)
        emit_check.compile_source(exe, doc, False)
    # Admission only, independent of Python's recursion limit and the native stack.
    emit_check.compile_source(exe, chain(1024, False))
    emit_check.compile_source(exe, chain(1024, True), False)
    print("call boundaries ok", flush=True)


MARKED = """fn apply(a:i32,b:i32,c:i32,d:i32)->i32{
    if d == 0 && a == 0 {return 1}
    let v=diff(plus(a,b),div(c,d))
    if v!=0 && div(a,c)>1 {return plus(v,d)}
    return v
}
fn diff(a:i32,b:i32)->i32{return @a-b}
fn div(a:i32,b:i32)->i32{return @a/b}
fn plus(a:i32,b:i32)->i32{return @a+b}"""


def expected(sites, a, b, c, d):
    def calc(index, op, x, y):
        return probe.arithmetic("i32", op, x, y, sites[index])

    try:
        if not d and not a:
            val = 1
        else:
            val = calc(0, "-", calc(2, "+", a, b), calc(1, "/", c, d))
            if val and calc(1, "/", a, c) > 1:
                val = calc(2, "+", val, d)
        return 0, f"{val}\n".encode(), b""
    except probe.Trap as exc:
        site, reason = exc.args
        return -signal.SIGABRT, b"", f"{site}: Nova trap: {reason}\n".encode()


def directed(root, exe, cc, san, smoke):
    lines = []
    sites = []
    for row, text in enumerate(MARKED.splitlines(), 1):
        if "@" in text:
            sites.append(f"{row}:{text.index('@') + 1}")
        lines.append(text.replace("@", ""))
    src = "\n".join(lines)
    main = """
#include <stdio.h>
#include <stdlib.h>
int main(int argc,char **argv){
    if(argc!=5)return 2;
    int32_t x[4];
    for(int i=0;i<4;i++) x[i]=(int32_t)strtoll(argv[i+1],0,10);
    printf("%d\\n",fn_apply(x[0],x[1],x[2],x[3]));
}
"""
    raw = emit_check.compile_source(exe, src)
    ref = probe.build(root, cc, v.check(src) + main, san).rename(root / "base")
    program = probe.build(root, cc, host.PREAMBLE + raw + main, san)
    values = [probe.LOW, -2, -1, 0, 1, 2, probe.HIGH]
    cases = list(product(values, repeat=4))
    if smoke:
        cases = random.Random(3637).sample(cases, 32)
    digest = sha256(src.encode())
    counts = Counter()
    for inputs in cases:
        args = list(map(str, inputs))
        oracle = expected(sites, *inputs)
        for binary in (program, ref):
            got = probe.observe(binary, args)
            assert got == oracle, (binary, inputs, oracle, got)
        counts[oracle[2].split(b": Nova trap: ")[0].decode() or "ok"] += 1
        digest.update(repr((args, got)).encode())
    if not smoke:
        assert set(sites) <= counts.keys(), (sites, counts)
    print("arguments", len(cases), dict(counts), digest.hexdigest(), flush=True)


def sample(rng, index):
    _, entry, t = nested.sample(rng, index)
    params = ",".join(f"{letter}:{t}" for letter in "abcd")

    def expr(depth):
        if depth == 0 or rng.randrange(4) == 0:
            return rng.choice(list("abcd"))
        return f"op{index}_{rng.randrange(4)}({expr(depth - 1)},{expr(depth - 1)})"

    source = f"""fn case{index}({params})->bool{{
    var x=a
    var i:usize=0
    while i<2 {{
        i=i+1
        if x==0 || {expr(2)} > c {{x=op{index}_3(x,{expr(3)})}}
    }}
    return x==d && {expr(3)}>a
}}"""
    for j in range(4):
        op = rng.choice("+-*/%")
        src = f"fn op{index}_{j}(x:{t},y:{t})->{t}{{return x {op} y}}"
        source = source + "\n" + src if rng.randrange(2) else src + "\n" + source
    return source, entry, t


def main():
    if not __debug__:
        raise RuntimeError("run without -O")
    opt = ArgumentParser()
    opt.add_argument("--cc", choices=["cc", "gcc", "clang"], default="cc")
    opt.add_argument("--sanitize", action="store_true")
    opt.add_argument("--smoke", action="store_true")
    opt.add_argument("--count", type=int, default=144)
    opt.add_argument("--rows", type=int, default=24)
    opt.add_argument("--seed", type=int, default=3643)
    args = opt.parse_args()
    if args.count < 1 or args.rows < 1:
        opt.error("positive count and rows required")
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        exe = root / "emit"
        host.build(exe, args.cc, args.sanitize, calls=True)
        admission(exe, args.smoke)
        boundaries(root, exe, args.cc, args.sanitize)
        directed(root, exe, args.cc, args.sanitize, args.smoke)
        nested.run(
            root,
            exe,
            args.cc,
            args.sanitize,
            6 if args.smoke else args.count,
            5 if args.smoke else args.rows,
            args.seed,
            sample,
        )
        print("calls ok")


if __name__ == "__main__":
    main()
