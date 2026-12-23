"""Whole-local assignments. Admission by B0, outputs and traps by the C11 reference."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from itertools import product
from pathlib import Path
import resource
import tempfile

import arithmetic_check as probe
import arithmetic_host as host
import arithmetic_nested as nested
import emit_check
import verify as v

PRE = "struct Pair{x:i32\nok:bool}\n"
HEAD = "fn update(a:i32,b:usize,c:bool,t:Pair)->i32{\n"
VALUES = [
    "a",
    "b",
    "c",
    "t",
    "t.x",
    "t.ok",
    "0",
    "1",
    "4294967296",
    "a+1",
    "b-1",
    "c||b==0",
    "missing",
    "x",
    "x+1",
    "x==a",
    "Pair{ok:c,x:a}",
    "Pair{ok:c,x:t.x+1}",
    "Pair{x:b,ok:0}",
    '"ok"',
]


def corpus(smoke):
    for kind, initial, destination, expr in product(
        ["var", "let"],
        ["a", "b", "c", "t", '"s"'],
        ["x", "a", "b", "c", "t", "missing", "(x)"],
        VALUES[:3] if smoke else VALUES,
    ):
        yield PRE + HEAD + f"{kind} x={initial}\n{destination}={expr}\nreturn a\n" + "}"
    for source in [
        "var x=a\nif c{x=a+1}else{x=a-1}\nx=x-2\nreturn x",
        "var x=a\nif c{let y=a\nx=y}else{var y=a\ny=1\nx=y}\nreturn x",
        "var x=t\nx=Pair{ok:!x.ok,x:x.x+1}\nreturn x.x",
        "var x:usize=18446744073709551615\nx=x+1\nreturn a",
        "var x=b\nx=0\nx=x-1\nreturn a",
        "if c{var x=a}\nx=2\nreturn a",
        "if c{var x=a}else{x=1}\nreturn a",
        "if c{var x=a\nx=3}else{let x=a\nx=3}\nreturn a",
        "var x=a\nif c{return a\nx=2}\nreturn x",
        "var x=a\nif c{x=missing}\nreturn x",
        "var x=true\nx=false && missing\nreturn a",
        "var x=a\nif c{var x=2\nx=a}\nreturn x",
        "var x=a\nx=1/0\nreturn x",
    ]:
        yield PRE + HEAD + source + "\n}"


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
    print("admission", dict(counts), digest.hexdigest(), flush=True)
    # Legal B0 beyond this profile. A refusal must discard even a preceding body.
    for extra in [
        "var q=t\nq.x=1\nreturn q.x",
        "var q=a\nwhile q>0{q=q-1}\nreturn q",
        "var q=a\nq=prior()\nreturn q",
    ]:
        src = PRE + "fn prior()->i32{return 0}\n" + HEAD + extra + "\n}"
        v.check(src)
        emit_check.compile_source(exe, src, False)


def sample(rng, index):
    _, entry, t = nested.sample(rng, index)
    params = ",".join(f"{letter}:{t}" for letter in "abcd")
    names = ["a", "b", "c", "d", "x", "y"]

    def calculation():
        left, right = rng.choices(names, k=2)
        return left + " " + rng.choice("+-*/%") + " " + right

    def cond():
        return f"flag {rng.choice(['&&', '||'])} {calculation()} > x"

    def body(level):
        lines = []
        for _ in range(rng.randint(1, 3)):
            if rng.randrange(4) == 0:
                lines.append("flag=" + cond())
            else:
                lines.append(rng.choice(["x", "y"]) + "=" + calculation())
        if level:
            lines += [
                "if " + cond() + " {",
                body(level - 1),
                "}else{",
                body(level - 1),
                "}",
            ]
        else:
            lines += ["var hold=x", "x=y", "y=hold"]
        return "\n".join(lines)

    source = f"fn case{index}({params})->bool{{\nvar x=a\nvar y=b\nvar flag=c>d\n"
    source += body(rng.randrange(3)) + "\nreturn flag || x>y\n}"
    return source, entry, t


def sequential(root, exe, cc, san):
    source = (
        PRE
        + """fn apply(a:i32,b:i32,swap:bool)->Pair{
    var t=Pair{x:a,ok:swap}
    var v=b
    if swap {
        let saved=t.x
        t=Pair{x:v,ok:!t.ok}
        v=saved
    } else {
        let saved=t.ok
        t=Pair{ok:!saved,x:t.x}
    }
    t=Pair{x:t.x-v,ok:t.ok}
    return t
}"""
    )
    code = emit_check.compile_source(exe, source)
    emit_check.compile_source(exe, source, False, len(code) - 1)
    assert emit_check.compile_source(exe, source, True, len(code)) == code
    main = """
int main(void){
    for(int a=-17;a<=17;a++) for(int b=-17;b<=17;b++) for(int s=0;s<2;s++){
        S_Pair t=fn_apply(a,b,s);
        if(t.f_ok==s || t.f_x!=(s ? b-a : a-b)) return 1;
    }
    return 0;
}
"""
    for unit in (host.PREAMBLE + code, v.check(source)):
        assert probe.observe(probe.build(root, cc, unit + main, san), []) == (
            0,
            b"",
            b"",
        )
    print("sequential", 35 * 35 * 2, flush=True)


def main():
    if not __debug__:
        raise RuntimeError("run without -O")
    opt = ArgumentParser()
    opt.add_argument("--cc", choices=["cc", "gcc", "clang"], default="cc")
    opt.add_argument("--sanitize", action="store_true")
    opt.add_argument("--smoke", action="store_true")
    opt.add_argument("--count", type=int, default=144)
    opt.add_argument("--rows", type=int, default=24)
    opt.add_argument("--seed", type=int, default=3557)
    args = opt.parse_args()
    if args.count < 1 or args.rows < 1:
        opt.error("positive count and rows required")
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        exe = root / "emit"
        host.build(exe, args.cc, args.sanitize, updates=True)
        admission(exe, args.smoke)
        sequential(root, exe, args.cc, args.sanitize)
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
        print("updates ok")


if __name__ == "__main__":
    main()
