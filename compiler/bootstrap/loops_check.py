"""Differential checks for bounded executions and reachability in the loop profile."""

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


def shapes():
    # Some forms diverge. Admission only. An inner break never exits an outer loop.
    for keyword, first, last, tail in product(
        ["loop", "while b"],
        [
            "",
            "continue",
            "break",
            "return x",
            "if b{break}",
            "if b{}else{continue}",
            "if b{break}else{continue}",
            "if b{return x}else{break}",
            "if b{if !b{break}}",
            "while b{break}",
            "loop{break}",
            "loop{continue}",
            "loop{if b {break}else{return x}}",
            "while b{loop{break}\ncontinue}",
            "if b{var y=x\ny=x+1}else{break}",
        ],
        ["", "break", "continue", "return x", "x=x+1", "let y=1", "if b{break}"],
        ["", "return x", "continue", "break", "return y"],
    ):
        yield f"fn f(b:bool)->i32{{var x=0\n{keyword}{{\n{first}\n{last}\n}}\n{tail}\n}}"
    for body in [
        "break",
        "continue",
        "while 1{break}\nreturn 1",
        "while b{if b{continue}\nbreak}\nreturn 1",
        "loop{if b{loop{break}}\ncontinue}\nreturn 1",
        "if b{break}\nreturn 1",
        "loop{break}\nbreak",
        "while b{var x=1}\nreturn x",
        "while b{var x=1}\nvar x=2\nreturn x",
        "loop{if b{break}\nvar x=1}\nx=2\nreturn x",
    ]:
        yield f"fn f(b:bool)->i32{{{body}}}"


def admission(exe):
    counts = Counter()
    digest = sha256()
    for doc in dict.fromkeys(shapes()):
        try:
            v.check(doc)
            ok = True
        except v.Error:
            ok = False
        code = emit_check.compile_source(exe, doc, ok)
        counts[ok] += 1
        digest.update((doc + "\0" + code + "\0").encode())
    assert counts[True] and counts[False]
    print("loop shapes", dict(counts), digest.hexdigest(), flush=True)
    for n in (64, 65):
        src = "fn f(b:bool)->i32{" + "while b{" * n + "break\n}\n" * n + "\nreturn 0}"
        v.check(src)
        code = emit_check.compile_source(exe, src, n == 64)
        if code:
            emit_check.compile_source(exe, src, False, len(code) - 1)
            assert emit_check.compile_source(exe, src, True, len(code)) == code


MARKED = """fn walk(a:i32,b:i32,n:i32,skip:i32)->i32{
    var i=0
    var acc=a
    while i<n && @b / (3-i) >= 0 {
        i=i+1
        if i==skip {continue}
        var j=0
        loop {
            if j==i {break}
            j=j+1
            if j==2 {continue}
            acc=@acc + (@a % (b-j))
            if acc==0 {break}
        }
        if i==2 && b==1 {break}
    }
    return @acc - b
}"""


def expected(sites, a, b, n, skip):
    def calc(index, op, x, y):
        return probe.arithmetic("i32", op, x, y, sites[index])

    try:
        acc = a
        for i in range(1, n + 1):
            if calc(0, "/", b, 4 - i) < 0:
                break
            if i == skip:
                continue
            for j in range(1, i + 1):
                if j == 2:
                    continue
                acc = calc(1, "+", acc, calc(2, "%", a, b - j))
                if not acc:
                    break
            if i == 2 and b == 1:
                break
        return 0, f"{calc(3, '-', acc, b)}\n".encode(), b""
    except probe.Trap as exc:
        site, reason = exc.args
        return -signal.SIGABRT, b"", f"{site}: Nova trap: {reason}\n".encode()


def directed(root, exe, cc, san, smoke):
    lines = []
    sites = []
    for row, text in enumerate(MARKED.splitlines(), 1):
        while "@" in text:
            sites.append(f"{row}:{text.index('@') + 1}")
            text = text.replace("@", "", 1)
        lines.append(text)
    src = "\n".join(lines)
    main = """
#include <stdio.h>
#include <stdlib.h>
int main(int argc,char **argv){
    if(argc!=5)return 2;
    int32_t x[4];
    for(int i=0;i<4;i++) x[i]=(int32_t)strtoll(argv[i+1],0,10);
    printf("%d\\n",fn_walk(x[0],x[1],x[2],x[3]));
}
"""
    raw = emit_check.compile_source(exe, src)
    ref = probe.build(root, cc, v.check(src) + main, san).rename(root / "base")
    program = probe.build(root, cc, host.PREAMBLE + raw + main, san)
    values = [probe.LOW, -7, -1, 0, 1, 7, probe.HIGH]
    cases = list(
        product(values, [-3, -1, 0, 1, 2, 3, 4, probe.HIGH], range(6), range(4))
    )
    if smoke:
        cases = random.Random(3607).sample(cases, 48)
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
    print("walk", len(cases), dict(counts), digest.hexdigest(), flush=True)


def sample(rng, index):
    _, entry, t = nested.sample(rng, index)
    params = ",".join(f"{letter}:{t}" for letter in "abcd")
    names = ["a", "b", "c", "d", "x", "y", "i", "j"]

    def calculation():
        left, right = rng.choices(names, k=2)
        return left + " " + rng.choice("+-*/%") + " " + right

    def step():
        return rng.choice(["x", "y"]) + "=" + calculation()

    def condition():
        return f"{rng.choice(names)} {rng.choice(['==', '!=', '<', '>'])} {rng.choice(names)}"

    # Every back edge goes through a bounded induction update. The condition
    # after && can still trap on any iteration, including after a continue.
    lo = rng.randrange(1, 8)
    hi = rng.randrange(1, 6)
    source = f"""fn case{index}({params})->bool{{
    var x=a
    var y=b
    var i:{t}=0
    var j:{t}=0
    while i<{lo} && (a==c || {calculation()}!=y){{
        i=i+1
        if {condition()} {{continue}}
        j=0
        loop {{
            if j>={hi} {{break}}
            j=j+1
            if {condition()} {{continue}}
            {step()}
            if {condition()} {{break}}else{{{step()}}}
        }}
        if {condition()} {{break}}
        {step()}
    }}
    return x>y || i==j
}}"""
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
    opt.add_argument("--seed", type=int, default=3613)
    args = opt.parse_args()
    if args.count < 1 or args.rows < 1:
        opt.error("positive count and rows required")
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        exe = root / "emit"
        host.build(exe, args.cc, args.sanitize, loops=True)
        admission(exe)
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
        print("loops ok")


if __name__ == "__main__":
    main()
