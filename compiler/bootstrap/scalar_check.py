"""Audit statement outcomes and all intermediate atoms of successful modules."""

from argparse import ArgumentParser
from itertools import chain, product
from pathlib import Path
import random
import struct
import subprocess as sp
import tempfile

import bind_ref
import local_check
import local_cycle
import projection_check as base
from scalar_ref import Expected

program = local_check.program


class Audit(base.Audit):
    expected = Expected

    def extra(self, expected, rows, raw, offset):
        if all(r[0] <= 1 for r in rows):
            (count,) = struct.unpack_from("<Q", raw, offset)
            assert count == len(expected.atoms)
            data = struct.unpack_from(f"<{count}Q", raw, offset + 8)
            assert list(data) == expected.atoms
            self.stats["atoms"] += count
            return offset + 8 + 8 * count
        return offset


OPS = ["+", "-", "*", "/", "%", "<", "<=", ">", ">=", "==", "!=", "&&", "||"]
ATOMS = [
    "i",
    "u",
    "b",
    "0",
    "2147483648",
    "true",
    "s",
    '"xy"',
    "s.len",
    "a.x",
    "a",
    "a.zz",
    "missing",
]
TYPES = ["i32", "usize", "bool", "R"]
MINIMUM = {"newline", "digit", "letter", "paired", "utf8_width"}


def sample(expr, result="bool", let=False):
    body = ("let y=" + expr + "\nreturn y") if let else "return " + expr
    return (
        "fn f(i:i32,u:usize,b:bool,s:String,a:R)->"
        + result
        + "{"
        + body
        + "}\nstruct R{x:usize\nw:bool}"
    )


def priority():
    for expr, ty, expected in [
        ("1+u", "usize", 1),
        ("1+2", "usize", 1),
        ("2147483648==u", "bool", 1),
        ("-2147483648", "i32", 1),
        ("-02147483648", "i32", 10),
        ("(-2147483648) / -1", "i32", 1),
        ("u % 0", "usize", 1),
        ("0 / 0", "i32", 1),
        ("true || missing", "bool", 2),
        ("a.zz + missing", "i32", 2),
        ("a.zz && missing", "bool", 3),
        ("(a.zz + bad) / missing", "i32", 2),
        ("(false + true) * missing", "i32", 11),
        ("i + (false && unknown)", "i32", 2),
        ("u + i + missing", "usize", 4),
        ("a == a", "bool", 11),
        ("a == i", "bool", 4),
        ('s == "ok"', "bool", 1),
        ("s + missing", "bool", 12),
        ("s.xxx + missing", "bool", 13),
        ("s.len + s.byte_len", "usize", 1),
        ("!u", "bool", 4),
        ("false && 0", "bool", 4),
        ("1+(u+2)", "usize", 1),
        ("1 + (2 + 3)", "bool", 4),
        ("u!=i", "bool", 4),
        ("0 > 2147483648", "bool", 10),
        ("u + 18446744073709551615", "usize", 1),
        ("u + 18446744073709551616", "usize", 10),
        ("a.x-1", "usize", 1),
        ("a.x.bad", "usize", 5),
        ("&i", "i32", 5),
        ("f(i,u,b,s,a)", "i32", 5),
    ]:
        s = sample(expr, ty)
        p = Expected(s)
        assert p.rows[0][0] == expected, (expr, p.rows, expected)
        yield s
    yield "fn f(){return 1 + 2}"
    yield "fn f(x:String)->bool{let y:String=x\nreturn y==x}"
    yield "fn f(a:i32)->i32{let b=a*2\nif b==0{return 1}\nreturn b-1}"
    yield "fn f()->usize{let n=1+2\nreturn n}"
    yield "fn f(a:usize)->usize{let n:usize=1+2\nreturn n}"
    yield "fn f(a:i32)->i32{let n:i32=1+2\nreturn n}"
    yield "fn f()->bool{let x=false\nif x {return x} else {return !x}}"
    yield 'fn f(s:String)->bool{let s2="ё"\nreturn s==s2}'
    yield "fn f(s:String)->bool{return (s).byte_len==2}"


def generated(n, seed):
    rng = random.Random(seed)
    choose = rng.choice

    def expression(d):
        if d == 0 or rng.randrange(4) == 0:
            return choose(
                ATOMS + ["-1", "false", "bad", "s.bad", "18446744073709551616"]
            )
        if rng.randrange(4) == 0:
            return choose(["!", "-"]) + "(" + expression(d - 1) + ")"
        return (
            "(" + expression(d - 1) + " " + choose(OPS) + " " + expression(d - 1) + ")"
        )

    def good(d, t):
        if not d or rng.randrange(5) == 0:
            return choose(
                {
                    "i32": ["0", "i", "4", "-2147483648"],
                    "usize": ["0", "1", "u", "a.x", "s.len"],
                    "bool": ["true", "b", "a.w", "false"],
                }[t]
            )
        if t == "bool":
            if rng.randrange(4) == 0:
                return "!(" + good(d - 1, t) + ")"
            if rng.randrange(4) == 0:
                return (
                    choose(["s", '"a"'])
                    + choose([" == ", " != "])
                    + choose(["s", '"x"'])
                )
            arg = choose(["i32", "usize", "bool"])
            op = choose(["==", "!=", "&&", "||"] if arg == "bool" else OPS[5:11])
        else:
            arg = t
            op = choose(OPS[:5])
        return "(" + good(d - 1, arg) + " " + op + " " + good(d - 1, arg) + ")"

    for i in range(n):
        d = rng.randrange(1, 6)
        if i % 3 == 0:
            t = choose(TYPES[:3])
            # A context-free comparison of unsuffixed numbers may still infer i32.
            yield sample(good(d, t), t)
        else:
            yield sample(expression(d), choose(TYPES), i % 4 == 0)


def deep(runners, n):
    # One flat chain, a deeply right-nested tree and a long unary expression.
    for expr, ty, length, atom in [
        ("x" + "+1" * n, "usize", 2 * n + 1, 2),
        ("(1+" * n + "x" + ")" * n, "usize", 2 * n + 1, 2),
        ("!" * n + "x", "bool", n + 1, 3),
    ]:
        src = f"fn f(x:{ty})->{ty}{{return {expr}}}".encode()
        header = base.PAIR.pack(len(src), 1)
        word = struct.Struct("<Q").pack
        expected = (
            base.PAIR.pack(0, 1)
            + base.ROW.pack(1, 1, atom, atom)
            + word(length)
            + word(atom) * length
        )
        for exe in runners.values():
            assert sp.check_output([exe], input=header + src, timeout=60) == expected
    print("expression depth ok", n, flush=True)


def own(src):
    ref = bind_ref.Reference(src)
    e = Expected(src)
    names = []
    for h, row in zip(ref.tree.heads, e.rows, strict=True):
        assert row[0] in (0, 1, 5), row
        if row[0] == 1:
            names.append(ref.items[h[0]][0])
    assert MINIMUM <= set(names)
    print("verified functions", len(names), len(ref.tree.functions), *names)
    print("library", len(ref.items), len(ref.tree.records), "atoms", len(e.atoms))


def main():
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("--random", type=int, default=3000)
    opt.add_argument("--seed", type=int, default=2713)
    opt.add_argument("--smoke", action="store_true")
    mode = opt.add_mutually_exclusive_group()
    mode.add_argument("--sanitize", action="store_true")
    mode.add_argument("--schedule", action="store_true")
    args = opt.parse_args()
    src = program()
    own(src)
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        stream = generated(16 if args.smoke else args.random, args.seed)
        if args.schedule:
            local_cycle.cycle(
                root, src, "scalar_probe.c", Audit, chain(priority(), stream)
            )
            return
        runners = base.names_check.build(
            root, args.smoke, args.sanitize, program, "scalar_probe.c"
        )
        audit = Audit(runners)
        audit.add(src, True)
        audit.report("self")
        for s in priority():
            audit.add(s, True)
        audit.flush()
        print("priority ok")
        for s in chain(local_check.samples(), local_check.priority()):
            audit.add(s, True)
        if not args.smoke:
            for _, s in base.v.corpus():
                audit.add(s, True)
            for op, a, b, r in product(OPS, ATOMS, ATOMS, TYPES):
                audit.add(sample(a + " " + op + " " + b, r))
        audit.report("cases")
        for s in stream:
            audit.add(s)
        audit.report("all")
        deep(runners, 128 if args.smoke else 16384)


if __name__ == "__main__":
    main()
