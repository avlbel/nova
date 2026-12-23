"""B4 record construction. Independent schema and source-order value checks."""

from argparse import ArgumentParser
from itertools import chain, permutations
from pathlib import Path
import random
import tempfile

import bind_ref
import local_cycle
from local_ref import Failure
import scalar_check as base
import scalar_ref
import subset


class Expected(scalar_ref.Expected):
    def supported(self, x):
        if x.op == "record":
            _, fields = x.args
            return all(self.simple(v) for _, v in fields)
        return self.simple(x)

    def simple(self, x):
        return all(n.op != "record" for n in subset.nodes(x)) and super().supported(x)

    def scalar(self, tree, x, want, env):
        if x.op != "record":
            return super().scalar(tree, x, want, env)
        t, fields = x.args
        schema = tree.records.get(t)
        if schema is None or sorted(k for k, _ in fields) != sorted(schema):
            raise Failure(14, self.index[x.pos], 0, 0)
        for k, v in fields:
            self.scalar(tree, v, schema[k], env)
        if want and want != t:
            raise Failure(4, self.index[x.pos], self.types[want], self.types[t])
        self.atoms.append(self.types[t])
        return t


class Audit(base.Audit):
    expected = Expected


def directed():
    head = "fn f(x:usize,b:bool,t:T)->T{"
    tail = "}\nstruct T{x:usize\nb:bool}\nstruct U{x:usize\nb:bool}"
    for body, kind in [
        ("return T{x:x,b:b}", 1),
        ("return T{b:x>0 && b,x:x+2}", 1),
        ("let q=T{b:b,x:x}\nlet z=q.x\nreturn T{x:z,b:q.b}", 1),
        ("let q:T=U{b:b,x:x}\nreturn t", 4),
        ("let q:U=T{x:x,b:1}\nreturn t", 4),
        ("let q:U=T{x:missing,b:b}\nreturn t", 2),
        ("let x=T{x:missing}\nreturn t", 6),
        ("return T{x:bad,b:0}", 2),
        ("return T{b:0,x:bad}", 4),
        ("return T{b:missing,x:0,b:bad}", 14),
        ("return T{b:missing,b:bad}", 14),
        ("return T{b:missing,z:bad}", 14),
        ("return Missing{x:x,b:b}", 14),
        ("return f{x:x,b:b}", 14),
        ("return U{b:missing,x:x}", 2),
        ("return T{}", 14),
        ("return T{x:18446744073709551615,b:true}", 1),
        ("return T{x:18446744073709551616,b:true}", 10),
        ("return T{x:T{x:x,b:b},b:b}", 5),
        ("return T{x:foo(x),b:b}", 5),
        ("let q=T{x:x,b:b}\nif q.b{return q}\nreturn T{x:x,b:b}", 1),
    ]:
        s = head + body + tail
        e = Expected(s)
        assert not e.status and e.rows[0][0] == kind, (s, e.rows)
        yield s
    yield "fn f()->Z{return Z{}}\nstruct Z{}"
    yield "struct T{T:usize}\nfn f(T:usize)->T{return T{T:T}}"
    yield "struct T{T:usize}\nfn f(T:usize)->T{return T{z:T}}\nfn g(T:usize)->T{return T{T:T}}"
    yield "fn f(x:bool)->R{if x{return R{x:x}}else{return R{x:!x}}}\nstruct R{x:bool}"
    for fields in permutations(["x:1", "y:true", "z:-2147483648", "s:1+3"]):
        yield (
            "struct R{x:usize\ny:bool\nz:i32\ns:i32}\nfn f()->R{return R{"
            + ",".join(fields)
            + "}}"
        )


def wide(n):
    fields = "\n".join(f"a{i}:usize" for i in range(n))
    pairs = [f"a{i}:{i}" for i in reversed(range(n))]
    prefix = "struct R{" + fields + "}\nfn f()->R{return R{"
    yield prefix + ",".join(pairs) + "}}"
    pairs[0] = f"a{n - 1}:unknown"
    pairs[-1] = "a1:0"
    yield prefix + ",".join(pairs) + "}}"


def generated(n, seed):
    rng = random.Random(seed)
    choose = rng.choice
    values = {
        "usize": ["x", "t.x", "0", "18446744073709551615", "1+x", "s.len"],
        "i32": ["y", "0", "-2147483648", "t.y", "y-1", "1*2"],
        "bool": ["b", "t.b", "x>=1", "!b", "true", 's==""'],
    }
    for j in range(n):
        schema = [("x", "usize"), ("y", "i32"), ("b", "bool")]
        schema += [(f"a{i}", choose(tuple(values))) for i in range(rng.randrange(6))]
        fields = [(k, choose(values[t])) for k, t in schema]
        rng.shuffle(fields)
        for _ in range(j % 4):
            i = rng.randrange(len(fields))
            k, v = fields[i]
            fields[i] = choose(
                [
                    (
                        k,
                        choose(
                            [
                                "wrong",
                                "true",
                                "1",
                                "t.bad",
                                "18446744073709551616",
                                '""',
                            ]
                        ),
                    ),
                    (choose(["bad", "x", "y", "b"]), v),
                ]
            )
        if j % 11 == 1:
            fields.pop()
        if j % 13 == 2:
            fields.append(choose(fields))
        rhs = "R{" + ",".join(k + ":" + v for k, v in fields) + "}"
        body = choose(
            [
                "return " + rhs,
                "let q=" + rhs + "\nreturn q",
                "var q:R=" + rhs + "\nif b{return q}\nreturn t",
                "if b{return t}\nreturn " + rhs,
            ]
        )
        struct = "struct R{" + "\n".join(k + ":" + t for k, t in schema) + "}"
        fn = "fn f(x:usize,y:i32,b:bool,s:String,t:R)->R{" + body + "}"
        yield "\n".join([struct, fn] if j % 2 else [fn, struct])


def own(src):
    ref = bind_ref.Reference(src)
    e = Expected(src)
    names = []
    assert not e.status
    for h, row in zip(ref.tree.heads, e.rows, strict=True):
        assert row[0] in (0, 1, 5), row
        if row[0] == 1:
            names.append(ref.items[h[0]][0])
    assert {"state", "enter_expr", "verdict"} <= set(names)
    print("own", len(names), len(ref.tree.functions), *names, flush=True)
    lines = src.splitlines(keepends=True)
    pieces = []
    for h, row in zip(ref.tree.heads, e.rows, strict=True):
        if row[0] in (0, 1):
            a, b = [int(ref.items[i - 1][1].split(":")[0]) for i in (h[0], h[-1])]
            pieces.append("".join(lines[a - 1 : b]))
    library = "\n".join(pieces)
    subset.check(library)
    print(
        "extracted",
        len(pieces),
        "headers",
        len(Expected(library).atoms),
        "atoms",
        flush=True,
    )
    return library


def main():
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("--random", type=int, default=3000)
    opt.add_argument("--seed", type=int, default=3251)
    opt.add_argument("--smoke", action="store_true")
    mode = opt.add_mutually_exclusive_group()
    mode.add_argument("--sanitize", action="store_true")
    mode.add_argument("--mixed", action="store_true")
    args = opt.parse_args()
    src = base.program()
    library = own(src)
    cases = chain(directed(), wide(32 if args.smoke else 8192))
    stream = generated(24 if args.smoke else args.random, args.seed)
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        if args.mixed:
            import emit_host

            local_cycle.cycle(
                root,
                src,
                "record_probe.c",
                Audit,
                chain([library], cases, stream),
                mixed=emit_host.build,
            )
            return
        runs = base.base.names_check.build(
            root, args.smoke, args.sanitize, base.program, "record_probe.c"
        )
        audit = Audit(runs)
        for s in (src, library):
            audit.add(s, True)
        audit.report("self")
        for s in cases:
            audit.add(s, True)
        audit.report("priority")
        assert not audit.stats["syntax"]
        for s in stream:
            audit.add(s)
        audit.report("all")
        assert not audit.stats["syntax"]


if __name__ == "__main__":
    main()
