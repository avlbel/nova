"""Nested conditions, boundaries and first-trap differential against C11 via Python."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from pathlib import Path
import random
import resource
import signal
import tempfile

import arithmetic_check as probe
import arithmetic_host
import emit_check
import verify as v


def edges(root, exe, cc, san):
    def unary(n):
        return "fn n(x:bool)->bool{return " + "!" * n + "x}"

    def lazy(n):
        return "fn n(x:bool)->bool{return " + "x&&(" * n + "x" + ")" * n + "}"

    cases = [
        unary(255),
        lazy(64),
        "fn n(a:i32)->i32{return a - -2147483648}",
        "fn n(x:usize)->usize{return x%18446744073709551615}",
        'fn n(x:String)->bool{return x=="Ж" || 1/0==0}',
        "struct T{v:i32}\nfn n(x:T)->i32{return x.v+1}",
        "struct T{x:bool\ny:bool}\nfn n(x:bool)->T{return T{y:x&&1/0==0,x:x||1/0==0}}",
    ]
    checks = [
        "return fn_n(true) || !fn_n(false);",
        "return !fn_n(true) || fn_n(false);",
        "return fn_n(INT32_MIN) != 0;",
        "return fn_n(SIZE_MAX) != 0;",
        'return !fn_n((NString){(const uint8_t *)"Ж",2});',
        "return fn_n((S_T){2}) != 3;",
        "return fn_n(true).f_x;",
    ]
    for src, body, trap in zip(cases, checks, [False] * 6 + [True], strict=True):
        v.check(src)
        code = emit_check.compile_source(exe, src)
        emit_check.compile_source(exe, src, False, len(code) - 1)
        assert emit_check.compile_source(exe, src, True, len(code)) == code
        main = "\nint main(void){" + body + "}\n"
        unit = probe.build(root, cc, arithmetic_host.PREAMBLE + code + main, san)
        got = probe.observe(unit, [])
        if trap:
            ref = probe.build(root, cc, v.check(src) + main, san)
            assert (
                got == probe.observe(ref, [])
                and got[0] == -signal.SIGABRT
                and got[2].endswith(b": Nova trap: zero divisor\n")
            ), got
        else:
            assert got == (0, b"", b""), got
    bad = [
        unary(256),
        lazy(65),
        "fn n(x:i32)->i32{let y=x+1\nreturn y}",
        "fn n(x:i32)->i32{if x>0{return x}\nreturn -x}",
        "fn n(x:i32)->i32{return x+true}",
        "fn n()->i32{return 2147483648}",
        "fn n(x:i32)->i32{return x+1}\nfn bad()->i32{return missing}",
        "fn n(x:i32)->i32{return x+1}\nfn bad()->i32{var x=2\nreturn x}",
    ]
    for src in bad:
        emit_check.compile_source(exe, src, False)
    print("edges", len(cases), "refused", len(bad), flush=True)


def sample(rng, index):
    signed = index % 2 == 0
    t = "i32" if signed else "usize"

    def number(n):
        if not n or rng.randrange(3) == 0:
            return rng.choice(
                ["a", "b", "c", "d", "0", "1", "-2147483648" if signed else "2"]
            )
        op = rng.choice("+-*/%")
        return f"({number(n - 1)} {op} {number(n - 1)})"

    def condition(n):
        if not n or rng.randrange(3) == 0:
            op = rng.choice(["==", "!=", "<", ">="])
            return f"({number(2)} {op} {number(2)})"
        op = rng.choice(["&&", "||"])
        return f"({condition(n - 1)} {op} {condition(n - 1)})"

    params = ",".join(f"{letter}:{t}" for letter in "abcd")
    name = f"case{index}"
    source = f"fn {name}({params})->bool{{\n    return {condition(3)}\n}}"
    convert = "(int32_t)strtoll" if signed else "(size_t)strtoull"
    args = ",".join(f"{convert}(argv[{i}],0,10)" for i in range(2, 6))
    entry = f'case {index}:printf("%d\\n",fn_{name}({args}));return 0;'
    return source, entry, t


def run(root, exe, cc, san, n, rows, seed, make=sample):
    rng = random.Random(seed)
    totals = Counter()
    digest = sha256()
    for start in range(0, n, 12):
        batch = [make(rng, i) for i in range(start, min(start + 12, n))]
        source = "\n".join(s for s, _, _ in batch)
        digest.update(source.encode())
        driver = (
            """
#include <stdio.h>
#include <stdlib.h>
int main(int argc,char **argv){
if(argc!=6)return 2;
switch(atoi(argv[1])){
"""
            + "\n".join(line for _, line, _ in batch)
            + "\n}return 2;}\n"
        )
        ref = probe.build(root, cc, v.check(source) + driver, san).rename(
            root / "reference"
        )
        actual = arithmetic_host.PREAMBLE + emit_check.compile_source(exe, source)
        candidate = probe.build(root, cc, actual + driver, san)
        for i, (_, _, t) in enumerate(batch, start):
            values = probe.VALUES[t]
            for j in range(rows):
                row = [0] * 4 if not j else rng.choices(values, k=4)
                args = [str(i), *map(str, row)]
                result = probe.observe(ref, args)
                got = probe.observe(candidate, args)
                assert result == got, (i, args, result, got, source)
                rc, out, err = result
                if rc == 0:
                    assert out in (b"0\n", b"1\n") and not err
                    totals[out.decode().strip()] += 1
                else:
                    assert rc == -signal.SIGABRT and not out and b": Nova trap: " in err
                    totals[err.split(b": Nova trap: ")[-1].decode().strip()] += 1
                digest.update(repr((args, result)).encode())
    print(
        cc,
        "san" if san else "ordinary",
        n,
        rows,
        seed,
        dict(totals),
        digest.hexdigest(),
        flush=True,
    )


def main():
    if not __debug__:
        raise RuntimeError("run without -O")
    opt = ArgumentParser()
    opt.add_argument("--cc", default="cc", choices=["cc", "gcc", "clang"])
    opt.add_argument("--sanitize", action="store_true")
    opt.add_argument("--count", type=int, default=96)
    opt.add_argument("--rows", type=int, default=24)
    opt.add_argument("--seed", type=int, default=3461)
    args = opt.parse_args()
    if args.count <= 0 or args.rows <= 0:
        opt.error("positive count and rows required")
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        exe = root / "emit"
        arithmetic_host.build(exe, args.cc, args.sanitize)
        edges(root, exe, args.cc, args.sanitize)
        run(root, exe, args.cc, args.sanitize, args.count, args.rows, args.seed)


if __name__ == "__main__":
    main()
