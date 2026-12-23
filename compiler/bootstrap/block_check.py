"""Checked B4 blocks. Exact traps, independent control flow and randomized C11 pairs."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from itertools import product
from pathlib import Path
import resource
import signal
import tempfile

import arithmetic_check as probe
import arithmetic_host as host
import arithmetic_nested as nested
import emit_check
import verify as v


MARKED = """struct Pack{
    value:i32
    valid:bool
}
fn decide(a:i32,b:i32,c:i32,d:i32)->i32{
    let x = @a + b
    var u:i32 = @c - d
    if d == 0 || @x / d > 0 {
        if b == 0 {return x}
        let z = @u / b
        return @z + x
    } else {
        var z = @x % c
        let box = Pack{valid:b == 0 || @c / b > 0,value:@u * z}
        if box.valid {return box.value}
    }
    return @u - x
}"""

DRIVER = """
#include <stdio.h>
#include <stdlib.h>
int main(int argc, char **argv){
    if(argc != 5) return 2;
    int32_t x[4];
    for(int i=0;i<4;i++) x[i]=(int32_t)strtoll(argv[i+1],0,10);
    printf("%d\\n",fn_decide(x[0],x[1],x[2],x[3]));
}
"""


def expected(sites, a, b, c, d):
    def calc(i, op, x, y):
        return probe.arithmetic("i32", op, x, y, sites[i])

    try:
        x = calc(0, "+", a, b)
        u = calc(1, "-", c, d)
        if not d or calc(2, "/", x, d) > 0:
            answer = x if not b else calc(4, "+", calc(3, "/", u, b), x)
        else:
            z = calc(5, "%", x, c)
            valid = not b or calc(6, "/", c, b) > 0
            value = calc(7, "*", u, z)
            answer = value if valid else calc(8, "-", u, x)
        return 0, f"{answer}\n".encode(), b""
    except probe.Trap as exc:
        site, reason = exc.args
        return -signal.SIGABRT, b"", f"{site}: Nova trap: {reason}\n".encode()


def directed(root, exe, cc, san, smoke):
    sites = []
    lines = []
    for row, text in enumerate(MARKED.splitlines(), 1):
        while "@" in text:
            sites.append(f"{row}:{text.index('@') + 1}")
            text = text.replace("@", "", 1)
        lines.append(text)
    src = "\n".join(lines)
    candidate = host.PREAMBLE + emit_check.compile_source(exe, src)
    ref = probe.build(root, cc, v.check(src) + DRIVER, san).rename(root / "base")
    program = probe.build(root, cc, candidate + DRIVER, san)
    values = [probe.LOW, -1, 0, 1, probe.HIGH] if not smoke else [-1, 0, 1]
    cases = list(product(values, repeat=4))
    cases.extend(
        [
            (probe.HIGH, 1, probe.LOW, 1),
            (probe.LOW, 0, 0, -1),
            (0, 0, 0, 0),
            (1, 1, 2, 0),
            (2, -1, probe.LOW, 0),
            (-2, 1, 1, 2),
            (probe.LOW, 0, -1, 1),
            (probe.LOW, 0, -1, probe.HIGH),
        ]
    )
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
    print("directed", len(cases), dict(counts), digest.hexdigest(), flush=True)


def boundaries(root, exe, cc, san):
    def wrapped(n):
        return "fn f(b:bool)->i32{" + "if b{" * n + "return 7" + "}" * n + "\nreturn 8}"

    def series(n):
        return (
            "fn f(a:i32)->i32{let v0=a\n"
            + "".join(f"let v{i}=v{i - 1}+1\n" for i in range(1, n + 1))
            + f"return v{n}"
            + "}"
        )

    def many(n):
        return "fn f(b:bool)->bool{let y=" + "!" * n + "b\nreturn y}"

    checks = [
        (wrapped(64), "fn_f(false)==8 && fn_f(true)==7"),
        (series(300), "fn_f(1)==301"),
        (many(255), "!fn_f(true) && fn_f(false)"),
        (
            "fn f(b:bool)->i32{if b{}else{}\nif !b{}else{let x=2+1\nreturn x}\nreturn 3}",
            "fn_f(true)==3 && fn_f(false)==3",
        ),
        (
            'fn f(b:bool)->bool{let s="Ж"\nif b{let x=s=="Ж"\nreturn x}else{var x=s!="Ж"\nreturn x}}',
            "fn_f(true) && !fn_f(false)",
        ),
        ("fn f(b:bool)->i32{if b{return 9}\nlet z=1/0\nreturn z}", "fn_f(true)==9"),
        (
            "fn f(a:i32)->i32{if a==0 {}else{if a>0 {return a}}\nreturn -a}",
            "fn_f(-5)==5 && fn_f(0)==0 && fn_f(3)==3",
        ),
    ]
    for src, check in checks:
        v.check(src)
        code = emit_check.compile_source(exe, src)
        assert emit_check.compile_source(exe, src, cap=len(code)) == code
        emit_check.compile_source(exe, src, False, len(code) - 1)
        body = host.PREAMBLE + code + f"\nint main(void){{return !({check});}}\n"
        assert probe.observe(probe.build(root, cc, body, san), []) == (0, b"", b"")
    invalid = [
        wrapped(65),
        many(256),
        "fn f()->i32{let x=x+1\nreturn x}",
        "fn f(a:i32)->i32{let a=a+1\nreturn a}",
        "fn f(b:bool)->i32{if b{let y=1}\nreturn y}",
        "fn f(b:bool)->i32{if b{return 1}}",
        "fn f(b:bool)->i32{if b{return 1}else{return 2}\nreturn 3}",
        "fn f(a:i32)->i32{var x=a+1\nx=x+1\nreturn x}",
        "fn f()->i32{if false {return true}\nreturn 3}",
        "fn f()->i32{var x=0\nloop {return x}}",
    ]
    for bad in invalid:
        emit_check.compile_source(exe, "fn prior()->i32{return 1+2}\n" + bad, False)
    print("block limits", len(checks), "refusals", len(invalid), flush=True)


def sample(rng, index):
    # Distinct statement trees with independent choices of both arms and joins.
    _, entry, t = nested.sample(rng, index)
    params = ",".join(f"{letter}:{t}" for letter in "abcd")

    def expr(names):
        x, y = rng.choices(names, k=2)
        return f"({x} {rng.choice('+-*/%')} {y})"

    def cond(names):
        x, y = rng.choices(names, k=2)
        return f"({x} {rng.choice(['==', '!=', '<', '>'])} {y} {rng.choice(['&&', '||'])} {expr(names)} != {x})"

    def group(level, names, last):
        vname = f"v{level}"
        lines = [f"{rng.choice(['let', 'var'])} {vname}:{t}={expr(names)}"]
        names = names + [vname]
        if level:
            lines += [
                "if " + cond(names) + " {",
                group(level - 1, names, rng.choice([True, False])),
                "}else{",
                group(level - 1, names, False),
                "}",
            ]
        if last:
            lines += ["return " + cond(names)]
        return "\n".join(lines)

    source = (
        f"fn case{index}({params})->bool{{\n"
        + group(rng.randint(1, 3), list("abcd"), True)
        + "\n}"
    )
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
    opt.add_argument("--seed", type=int, default=3511)
    args = opt.parse_args()
    if args.count <= 0 or args.rows <= 0:
        opt.error("positive count and rows required")
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        exe = root / "emit"
        host.build(exe, args.cc, args.sanitize, blocks=True)
        boundaries(root, exe, args.cc, args.sanitize)
        directed(root, exe, args.cc, args.sanitize, args.smoke)
        nested.run(
            root,
            exe,
            args.cc,
            args.sanitize,
            4 if args.smoke else args.count,
            5 if args.smoke else args.rows,
            args.seed,
            sample,
        )
        print("blocks ok")


if __name__ == "__main__":
    main()
