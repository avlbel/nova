"""Differential checks of B4 return decisions on actual B3 expression tables."""

from argparse import ArgumentParser
from collections import Counter
import hashlib
from itertools import chain, product
from pathlib import Path
import random
import struct
import subprocess as sp
import tempfile

import bind_ref
from bind_child import outcome
import names_check
import signature_check
import signature_ref
import verify as v

PAIR = struct.Struct("<2Q")
ROW = struct.Struct("<4Q")
OUTSIDE = (5, 0, 0, 0)


def program():
    return signature_check.program() + (v.HERE / "projection.nova").read_text()


class Expected:
    def __init__(self, source):
        p = signature_ref.Expected(source)
        self.n = len(p.sites)
        self.rows = []
        self.status = p.status
        if self.status:
            return
        try:
            bind_ref.Reference(source)
        except bind_ref.Outside:
            self.status = 24
            return
        self.types = {"i32": 1, "usize": 2, "bool": 3}
        self.types.update({k: p.sites[k] + 5 for k in p.tree.records})
        self.items = p.tree.original
        self.index = {pos: i for i, (_, pos) in enumerate(self.items)}
        for name in p.sites:
            row = (0, 0, 0, 0)
            if name in p.tree.functions:
                row = self.decision(p.tree, name)
            self.rows.append(row)

    def decision(self, tree, name):
        _, args, result, body = tree.functions[name]
        if result == "void" or len(body) != 1 or body[0].op != "return":
            return OUTSIDE
        expr = body[0].args[0]
        if expr is None:
            return OUTSIDE
        base = expr.args[0] if expr.op == "field" else expr
        if base.op != "id":
            return OUTSIDE
        want = self.types[result]
        key = base.args[0]
        start = self.index[base.pos]
        if key not in args:
            return (2, start, want, 0)
        actual = args[key]
        if actual not in self.types:
            return OUTSIDE
        at = self.index[expr.pos]
        if expr.op == "field":
            member = expr.args[1]
            record = tree.records.get(actual, {})
            if member not in record:
                field = (
                    next(
                        i
                        for i in range(start + 1, len(self.items))
                        if self.items[i][0] == "."
                    )
                    + 1
                )
                assert self.items[field][0] == member
                return (3, at, want, field)
            actual = record[member]
        return (1 if actual == result else 4, at, want, self.types[actual])

    def compare(self, source, rows):
        # Only if the entire module is supported. There are then no calls
        # and the visit order is the order of the declarations.
        if any(row[0] == 5 for row in rows):
            return "mixed"
        names = {v: k for k, v in self.types.items()}
        expected = None
        for tag, at, want, detail in rows:
            if tag in (0, 1):
                continue
            word, pos = self.items[at]
            if tag == 2:
                msg = "unknown variable " + word
            elif tag == 3:
                msg = "unknown field " + self.items[detail][0]
            else:
                msg = f"expected {names[want]}, got {names[detail]}"
            expected = ["E_TYPE", pos, msg, ()]
            break
        for ir in (False, True):
            got = outcome(source, ir)
            assert got == expected if expected else got[0] == "ok", (
                source[:220],
                expected,
                got,
            )
        return "error" if expected else "ok"


def samples():
    yield ""
    yield "struct R{}"
    yield "fn f(){}"
    yield "fn f(){return}"
    yield "fn f(a:i32)->usize { return a }"
    yield "fn f(a:i32)->usize{return a.unk}"
    yield "fn f(a:i32)->usize{return missing.x}"
    yield "fn f(a:A)->usize{return (a).x}\nstruct A{x:bool}"
    yield "fn f(a:A)->A{return a.zz}\nstruct A{}"
    yield "fn f(A:A) -> A { return A }\nstruct A{x:bool}"
    yield "struct R{x:i32}\nfn f(a:R)->i32{return a.x}\nfn z()->i32{return}"
    yield "fn f(x:i32)->i32{return ((x))}\nfn g(z:bool)->bool{return z}"
    yield "fn f(a:i32)->usize{return a}\nfn z(t:A)->A{return bad}\nstruct A{}"
    yield "fn f()->usize{return missing.x}\nfn g(a:A)->B{return a}\nstruct A{}\nstruct B{}"
    yield "fn f(s:String)->usize{return s.len}\nfn g(a:&Array<bool>)->usize{return a.len}"
    yield "fn f(a:i32)->i32{let x=a\nreturn a}\nfn g(a:i32)->i32{return a}"
    yield "fn f(a:i32)->i32{return a+0}\nfn g(x:i32)->i32{return (x).bad}"
    yield "fn f(a:i32)->i32{return a.x.y}"
    yield "fn f(a:i32)->i32{return a()}\nfn g(a:usize)->usize{return a}"
    yield "fn f(a:i32)->i32{if let z = a {return z}\nreturn a}"
    yield "fn f(a:Unknown)->i32{return 0}"


PLAIN = ["i32", "bool", "usize", "R", "S", "T"]
ARGS = [*PLAIN, "String", "&Array<R>", "&mut Array<i32>"]
EXPRS = [
    "a",
    "(a)",
    "a.x",
    "(a).x",
    "a.w",
    "bad",
    "bad.x",
    "b.z",
    "b",
    "a.x.w",
    "0",
    "a.len",
]
RECORDS = [
    "struct R{x:usize\nw:bool}",
    "struct S{x:usize\nw:bool}",
    "struct T{x:i32\nz:usize}",
]


def fn(name, arg, ret, expr):
    return f"fn {name}(a:{arg},b:T)->{ret}{{return {expr}}}"


def generated(n, seed):
    rng = random.Random(seed)
    for _ in range(n):
        docs = RECORDS + [
            fn(f"test{j}", rng.choice(ARGS), rng.choice(PLAIN), rng.choice(EXPRS))
            for j in range(rng.randint(1, 5))
        ]
        rng.shuffle(docs)
        yield "\n".join(docs)


class Audit:
    expected = Expected

    def __init__(self, runners):
        self.runners = runners
        self.stats = Counter()
        self.requests = hashlib.sha256()
        self.answers = hashlib.sha256()
        self.batch = []
        self.size = 0

    def add(self, s, limits=False):
        self.stats["sources"] += 1
        try:
            p = self.expected(s)
        except v.Error:
            self.stats["syntax"] += 1
            return
        self.batch.append((s, p, p.n, p.status))
        self.size += len(s)
        if limits and p.n and not p.status:
            for n in sorted({0, p.n - 1}):
                self.batch.append((s, p, n, 9))
                self.size += len(s)
        if self.size > 200000 or len(self.batch) >= 256:
            self.flush()

    def flush(self):
        if not self.batch:
            return
        request = bytearray()
        for s, _, n, _ in self.batch:
            data = s.encode()
            request.extend(PAIR.pack(len(data), n))
            request.extend(data)
        raw = None
        for key, exe in self.runners.items():
            proc = sp.run([exe], input=request, capture_output=True, timeout=120)
            assert not proc.returncode and not proc.stderr, (
                key,
                proc.returncode,
                proc.stderr[:300],
            )
            assert raw is None or proc.stdout == raw, key
            raw = proc.stdout
        self.requests.update(request)
        self.answers.update(raw)
        offset = 0
        for s, p, n, status in self.batch:
            code, count = PAIR.unpack_from(raw, offset)
            offset += PAIR.size
            assert code == status and count == (0 if code else n), (
                s[:200],
                code,
                status,
                count,
                n,
            )
            self.stats[f"status{code}"] += 1
            if code:
                continue
            rows = list(ROW.iter_unpack(raw[offset : offset + count * ROW.size]))
            offset += count * ROW.size
            assert rows == p.rows, (s[:200], p.rows[:8], rows[:8])
            self.stats.update(f"kind{r[0]}" for r in rows)
            self.stats[p.compare(s, rows)] += 1
            offset = self.extra(p, rows, raw, offset)
        assert offset == len(raw)
        self.batch.clear()
        self.size = 0

    def extra(self, expected, rows, raw, offset):
        return offset

    def report(self, label):
        self.flush()
        print(
            label,
            dict(self.stats),
            self.requests.hexdigest(),
            self.answers.hexdigest(),
            flush=True,
        )


def main():
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("--random", type=int, default=2000)
    opt.add_argument("--seed", type=int, default=2579)
    opt.add_argument("--smoke", action="store_true")
    opt.add_argument("--sanitize", action="store_true")
    args = opt.parse_args()
    with tempfile.TemporaryDirectory() as work:
        audit = Audit(
            names_check.build(
                Path(work), args.smoke, args.sanitize, program, "projection_probe.c"
            )
        )
        audit.add(program(), True)
        audit.report("self")
        for s in samples():
            audit.add(s, True)
        if not args.smoke:
            for s in chain((s for _, s in v.corpus()), signature_ref.cases()):
                audit.add(s, True)
            for a, r, x in product(ARGS, PLAIN, EXPRS):
                audit.add("\n".join([fn("f", a, r, x), *RECORDS]), True)
            fields = "\n".join("v" + str(i) + ":usize" for i in range(4096))
            audit.add(
                "fn read(a:Wide)->usize{return a.v4095}\nstruct Wide{" + fields + "}",
                True,
            )
        audit.report("cases")
        for s in generated(20 if args.smoke else args.random, args.seed):
            audit.add(s)
        audit.report("all")


if __name__ == "__main__":
    main()
