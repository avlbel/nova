"""Differential checks for B4 local values and nested branches."""

from argparse import ArgumentParser
from itertools import chain, product
from pathlib import Path
import random
import subprocess as sp
import tempfile

import projection_check as base
from local_ref import Expected

v = base.v


def program():
    return (
        base.program()
        + (v.HERE / "locals.nova").read_text()
        + (v.HERE / "scalar.nova").read_text()
    )


class Audit(base.Audit):
    expected = Expected


def priority():
    for body, kind in [
        ("let b=a\nreturn b", 1),
        ("let a:U=nope\nreturn bad", 6),
        ("let b:U=nope\nreturn bad", 7),
        ("let b=b\nreturn a", 2),
        ("var y=a\nlet y:Missing=bad\nreturn z", 6),
        ("if c {let b=a} else {var b=c}\nreturn b", 2),
        ("if c {let b=a\nreturn b} else {let b=a\nreturn b}", 1),
        ("if c {let x=a}\nlet x=a\nreturn x", 1),
        ("if c {return a} else {return a}\nlet a:U=nope", 8),
        ("if c {return a} else {if c {return a} else {return a}}\nreturn a", 8),
        ("if c {if c{return a}} else {return a}", 9),
        ("if c {} else {return a}", 9),
        ("if c {return a} else {}", 9),
        ("if c {return a}", 9),
        ("if c {let x=a} else {let x=x}", 2),
        ("if a {let a=bad}\nreturn c", 4),
        ("let r=r0\nlet b=r.x\nreturn b", 1),
        ("let r=r0\nvar b:bool=(r).x\nreturn b", 4),
        ("let r:S=r0\nreturn bad", 4),
        ("let r=r0\nvar b:bool=((r)).q\nreturn b", 3),
        ("let b:usize=18446744073709551615\nreturn a", 1),
        ("let b:usize=18446744073709551616\nreturn bad", 10),
        ("let b=2147483648\nreturn a", 10),
        ("let b=" + "0" * 101 + "\nreturn a", 10),
        ("let b=" + "0" * 100 + "\nreturn a", 1),
        ("return ٢", 1),
        ("return", 4),
        ("return a\nreturn f(a,c,r0)", 5),
        ("let x=a\nreturn x+1", 5),
        ("if c {return a} else {return r0.x}", 1),
    ]:
        s = (
            "fn f(a:i32,c:bool,r0:R)->i32{"
            + body
            + "}\nstruct R{x:i32}\nstruct S{x:i32}"
        )
        e = Expected(s)
        assert e.rows[0][0] == kind, (s, e.rows)
        yield s


def samples():
    yield from base.samples()
    for body in [
        "",
        "return",
        "return 0",
        "if b {return}",
        "let x=b\nif x {return} else {}",
        "return\nreturn",
    ]:
        yield f"fn f(b:bool){{{body}}}"
    yield "fn f(a:i32)->i32{let b=a\nreturn b}\nfn g(z:bool)->i32{let b=z\nreturn b}"
    yield "fn f()->usize{let x=2\nreturn x}\nfn g()->bool{return missing}"
    yield "fn f(a:i32)->i32{let a=bad\nreturn a}\nfn bad()->i32{return bad()}"
    yield "fn f(a:i32)->i32{let x: int[0..9]=2\nreturn a}"
    yield "fn f(a: String){let x: String=a}"
    yield "fn f(a:i32)->i32{let x: &Array<i32>=a\nreturn x}"
    yield "fn f(a:usize)->usize{if true{let x=a}\nif false{var x=a}\nreturn a}"
    yield "fn f(a:i32)->i32{\r\n// é\r\nlet b=a\r\nreturn b\r\n}"


def generated(n, seed):
    rng = random.Random(seed)
    choose = rng.choice

    def function(j):
        arg = choose(base.PLAIN)
        ret = choose([arg, *base.PLAIN])
        env = ["a", "b", "flag", "b.x", "true", "0"]
        if rng.randrange(3) == 0:
            env.extend(["bad", "bad.x", "q", "b.y", "a.error", "18446744073709551616"])

        def block(names, depth):
            parts = []
            names = names.copy()
            for k in range(rng.randrange(4)):
                if depth and rng.randrange(3) == 0:
                    cond = choose(["flag", "false", "b.w", choose(names)])
                    yes = block(names, depth - 1)
                    no = block(names, depth - 1)
                    parts.append(f"if {cond} {{\n{yes}}} else {{\n{no}}}")
                else:
                    word = choose(["let", "var"])
                    name = (
                        f"v{depth}_{k}" if rng.randrange(5) else choose(["a", "x", "y"])
                    )
                    hint = (
                        choose(["", "", "", ":i32", ":usize", ":R", ":bool", ":U"])
                        if rng.randrange(3) == 0
                        else ""
                    )
                    parts.append(f"{word} {name}{hint}={choose(names)}")
                    names.extend([name, name, name + ".x"])
            if (not depth == 3 and rng.randrange(3) == 0) or (
                depth == 3 and rng.randrange(7)
            ):
                parts.append("return " + choose(names))
            return "".join(p + "\n" for p in parts)

        return f"fn f{j}(a:{arg},b:R,flag:bool)->{ret}{{\n{block(env, 3)}}}"

    for i in range(n):
        if i % 4 == 0:
            # Guaranteed success, with both branches taking the same local name.
            k = rng.randrange(1, 7)
            fields = choose(["x", "w"])
            t = "usize" if fields == "x" else "bool"
            fold = "".join(f"let v{j}=v{j - 1}\n" for j in range(1, k + 1))
            docs = base.RECORDS + [
                f"fn f(a:R,p:bool)->{t}{{let v0=a\n{fold}if p{{var r=v{k}.{fields}\nreturn r}}else{{let r=a.{fields}\nreturn r}}}}"
            ]
        else:
            docs = base.RECORDS + [function(j) for j in range(rng.randint(1, 3))]
        rng.shuffle(docs)
        yield "\n".join(docs)


def deep(runners, depth):
    start = "fn f(b:bool)->bool{"
    yes = "if b {"
    end = "} else {return b}"
    for last, kind, at in [("", 1, 1), ("\nreturn b", 8, 0)]:
        source = start + yes * depth + "return b" + end * depth + last + "}"
        if last:
            at = v.Parser(source).items.index(("return", "2:1"))
        raw = source.encode()
        req = base.PAIR.pack(len(raw), 1) + raw
        for exe in runners.values():
            result = sp.check_output([exe], input=req, timeout=60)
            assert result == base.PAIR.pack(0, 1) + base.ROW.pack(
                kind, at, 3 if kind == 1 else 0, 3 if kind == 1 else 0
            ), (kind, at, base.ROW.unpack_from(result, 16))
    print("depth ok", depth, flush=True)


def main():
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("--random", type=int, default=2000)
    opt.add_argument("--seed", type=int, default=2601)
    opt.add_argument("--smoke", action="store_true")
    opt.add_argument("--sanitize", action="store_true")
    args = opt.parse_args()
    with tempfile.TemporaryDirectory() as work:
        runners = base.names_check.build(
            Path(work), args.smoke, args.sanitize, program, "local_probe.c"
        )
        audit = Audit(runners)
        audit.add(program(), True)
        audit.report("self")
        for s in priority():
            audit.add(s, True)
        audit.flush()
        print("priority ok", flush=True)
        for s in samples():
            audit.add(s, True)
        if not args.smoke:
            for s in chain((s for _, s in v.corpus()), base.signature_ref.cases()):
                audit.add(s, True)
            for x, t, r in product(
                ["0", "false", "a", "a.x", "bad", "r", "r.x"],
                ["", ":Missing", ":i32", ":usize", ":bool", ":R"],
                base.PLAIN,
            ):
                audit.add(
                    "\n".join(
                        [f"fn f(a:R)->{r}{{let r{t}={x}\nreturn r}}", *base.RECORDS]
                    ),
                    True,
                )
        audit.report("cases")
        for s in generated(20 if args.smoke else args.random, args.seed):
            audit.add(s)
        audit.report("all")
        deep(runners, 64 if args.smoke else 16384)


if __name__ == "__main__":
    main()
