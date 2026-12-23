"""B3. Whole-file differential test against Parser.parse, including its first error."""

from argparse import ArgumentParser
from collections import Counter
import hashlib
from pathlib import Path
import random
import struct
import subprocess as sp
import tempfile

import expr_check as e
import fields_check as f
import headers_check as h
import names_check as names
import verify as v
from syntax01 import Node

REQ = struct.Struct("<7Q")
REPLY = struct.Struct("<9Q")
STMT = struct.Struct("<8Q")
KINDS = "invalid var let while loop if return break continue assign do".split()
PARTS = "lexer names fields headers literals expr program".split()


def program():
    return "".join((v.HERE / (name + ".nova")).read_text() for name in PARTS)


class Observe(h.Observe):
    def __init__(self, s):
        super().__init__(s, True)
        self.depth = self.high = self.deepest = 0
        self.roots = []
        self.ends = []

    def expr(self, level=1, condition=False):
        if self.depth > self.high:
            self.high = self.depth
            self.deepest = self.i
        start = self.i
        self.depth += 1
        try:
            value = super().expr(level, condition)
        finally:
            self.depth -= 1
        if not self.depth:
            self.roots.append((start, self.i, value))
        return value

    def end(self):
        if self.body:
            self.ends.append(self.i)
        return super().end()

    def reference(self):
        try:
            self.parse()
        except v.Error as err:
            special = {
                f"expected '{{', got {self.tok!r}": 15,
                "expected fn, struct or entity": 17,
                "expected assignment or call": 23,
            }
            if err.message in special:
                assert (
                    err.pos == self.pos and err.code == "E_SYNTAX" and not err.related
                )
                status, first = special[err.message], 0
            elif self.inside or err.message.startswith("duplicate "):
                group = self.spans[self.first :] if self.inside else self.heads
                status, first = f.failure(
                    self, err, self.original, (item[0] for item in group)
                )
            else:
                return e.failure(self, err)
            split = self.original[self.i][0] != self.tok
            if split:
                assert (
                    self.original[self.i][0] == ">="
                    and self.tok == "="
                    and status in (5, 6, 7, 15)
                )
            return status, self.i, first, split
        self.check_tables()
        assert self.tok == ""
        return 0, self.i, 0, False


def restore(items, heads, stmts, nodes):
    """Recover function bodies from the output alone. Keep end sites for checking."""
    si = ni = 0
    ends = []
    bodies = {}

    def block(stop):
        nonlocal si, ni
        out = []
        while si < stop:
            kind, at, end, ty, x, y, other, finish = stmts[si]
            si += 1
            assert si <= other <= finish <= stop and at < end < len(items)
            word, pos = items[at]
            op = KINDS[kind]
            assert kind and (kind >= 9 or word == op)
            assert bool(x) or op in ("break", "continue", "loop", "return")
            assert not x or op not in ("break", "continue", "loop")
            assert bool(y) == (op == "assign")
            assert not ty or op in ("var", "let")
            args = []
            for last in (x, y):
                if last:
                    assert ni < last <= len(nodes)
                    args.append(e.decode(items, at, end, nodes[ni:last]))
                    ni = last
            if op in ("var", "let"):
                typ = None
                if ty:
                    assert at + 3 < ty < end and items[at + 2][0] == ":"
                    typ = f.canonical(items, at + 3, ty)
                    if items[ty - 1][0] == ">=":
                        typ = typ.removesuffix("=")
                args = [items[at + 1][0], typ, *args]
            if op in ("if", "while", "loop"):
                assert op == "if" or other == finish
                left = block(other)
                right = block(finish)
                args = [args[0] if args else None, left, right]
            else:
                assert si == other == finish
                if op == "return" and not args:
                    args = [None]
            ends.append(end)
            out.append(Node(pos, op, tuple(args)))
        return out

    for name, _, _, _, body, end in heads:
        if body:
            stop = si
            while stop < len(stmts) and stmts[stop][1] < end:
                assert stmts[stop][1] > body
                stop += 1
            bodies[items[name][0]] = block(stop)
    assert si == len(stmts) and ni == len(nodes)
    return bodies, ends


def examples():
    yield from h.examples()
    for expr, cond in e.examples():
        if cond:
            yield "fn f() { if " + expr + " {return} else {return} }"
        else:
            yield "fn f() { var x = " + expr + " }"
    for body in (
        "",
        "x",
        "x=0",
        "x[1] = f(x)",
        "x().field",
        "(x())",
        "break",
        "continue",
        "return",
        "return 3",
        "let a:Array<i32>=Array<i32>()",
        "var a: Store<Link<X>>=Store<Link<X>>(n)",
        "let a:Array<i32>==1",
        "var a: int[2..0]=0",
        "var a int",
        "let a =",
        "if true { } else { }",
        "if x { } else if y {}",
        "if x { }\nelse {}",
        "if let a = x { return a } else { loop { break } }",
        "while f() { if y {continue} else { return } }",
        "loop {return",
        "if true { loop { if false { x() } } }",
        "if x { y() } z()",
        'let s = "}"\n// {\r\nf(s)',
        "x = 0\r\nx = y //hello\r\n return x",
        'var x = "\\ud800"\nlet = bad',
        "f(x",
        "return (x <= 2 < 3)",
    ):
        yield "fn f(x: X) { " + body + " }\nfn g(){}"
        yield "fn f(x: X) { " + body + " }\nfn f(broken"
    for s in (
        "fn f() {",
        "fn f() { return",
        "fn f() { (return",
        "fn f() { return (",
        "fn f() { var x = 1",
        "fn f() { if x { } else",
        "fn f() { while",
        "fn f() { a = f()",
        "fn f() { a = f(x",
    ):
        yield s


def fuzz(count, seed):
    rng = random.Random(seed)
    simple = [
        "let x = 1",
        "var a: Array<X>=Array<X>()",
        "x[2] = foo(x)",
        "a.b()",
        "continue",
        "break",
        "return",
        "return none",
        "let y: int[0..9] = 4",
    ]
    tests = ["x", "true", "let p = f()", "x + 1 <= y && y != 0", "f(X{a:1})"]
    changes = [
        "",
        " ",
        "(",
        ")",
        "[",
        "]",
        "{",
        "}",
        "=",
        "==",
        "!",
        ".",
        "\n",
        "//",
        "else",
        "return",
        "?",
        ":",
        ",",
        "🐍",
        '"',
        ">",
    ]
    other = h.fuzz(count, seed + 1)
    for i, (value, cond) in enumerate(e.fuzz(count, seed + 2)):
        if i % 7 == 0:
            yield next(other)
            continue
        if i % 3 == 0:
            body = "if " + value + " { x() }" if cond else "return " + value
        else:
            body = rng.choice(("\r\n", "\n", "\r")).join(
                rng.choices(simple, k=rng.randrange(5))
            )
        for _ in range(rng.randrange(5)):
            prefix = rng.choice(
                ("loop", "if " + rng.choice(tests), "while " + rng.choice(tests))
            )
            body = prefix + " { " + body + " }"
            if prefix.startswith("if") and rng.randrange(2):
                body += " else { " + rng.choice(simple) + " }"
        s = (
            rng.choice(("", "struct X { a: i32 }\n"))
            + "fn f(x: X) -> X { "
            + body
            + " }"
            + rng.choice(("", "\nfn g() {}", "\nentity Q { key: usize }"))
        )
        for _ in range(rng.randrange(3)):
            pos = rng.randrange(len(s) + 1)
            s = s[:pos] + rng.choice(changes) + s[pos + rng.randrange(5) :]
        yield s


def changes(index):
    replacements = (b"", b'"', b"?", b"\n", b"=")
    for _, s in v.corpus():
        raw = s.encode()
        for start, end, *_ in v.oracle(s):
            if start != end:
                yield (raw[:start] + replacements[index] + raw[end:]).decode()


def unpack(data, offset, row):
    groups = []
    for fmt, count in zip((h.HEADER, f.FIELD, STMT, e.NODE), row[4:8], strict=True):
        end = offset + fmt.size * count
        groups.append(list(fmt.iter_unpack(data[offset:end])))
        offset = end
    return groups, offset


class Audit:
    def __init__(self, runners):
        self.runners = runners
        self.raw = bytearray()
        self.requests = []
        self.src = hashlib.sha256()
        self.out = hashlib.sha256()
        self.count = Counter()

    def flush(self):
        if not self.requests:
            return
        data = None
        for key, exe in self.runners.items():
            p = sp.run([exe], input=self.raw, capture_output=True, timeout=90)
            assert p.returncode == 0 and not p.stderr, (
                key,
                p.returncode,
                p.stderr[:600],
            )
            if data is None:
                data = p.stdout
            else:
                assert data == p.stdout, (key, "different stream")
        offset = 0
        for s, step, parser in self.requests:
            row = REPLY.unpack_from(data, offset)
            offset += REPLY.size
            assert row[:4] == step, (s[:240], row, step)
            groups, offset = unpack(data, offset, row)
            if isinstance(parser, list):
                assert groups == parser and not row[8]
            elif row[0]:
                assert not any(row[4:8])
                if parser is not None:
                    assert row[8] == parser.high
            else:
                heads, fields, stmts, nodes = groups
                assert (
                    heads == parser.heads
                    and fields == parser.spans
                    and row[8] == parser.high
                )
                bodies, ends = restore(parser.original, heads, stmts, nodes)
                assert ends == parser.ends and bodies == {
                    k: x[3] for k, x in parser.functions.items()
                }, s[:240]
                self.count.update(
                    headers=len(heads),
                    fields=len(fields),
                    statements=len(stmts),
                    nodes=len(nodes),
                )
        assert offset == len(data)
        self.src.update(self.raw)
        self.out.update(data)
        self.requests.clear()
        self.raw.clear()

    def send(self, s, step, p, limits):
        data = s.encode()
        self.raw.extend(REQ.pack(len(data), *limits))
        self.raw.extend(data)
        self.requests.append((s, step, p))
        self.count["calls"] += 1
        if len(self.requests) >= 512 or len(self.raw) > 500000:
            self.flush()

    def doc(self, s, limits=False):
        p = Observe(s)
        step = p.reference()
        self.count["files"] += 1
        self.count[f"status{step[0]}"] += 1
        n = len(p.original)
        if step[0]:
            self.send(s, step, p, [n] * 6)
            return
        m = sum(1 for _, _, x in p.roots for _ in e.nodes(x))
        caps = [len(p.heads), len(p.spans), len(p.ends), m, p.high, n]
        self.send(s, step, p, caps)
        if not limits:
            return
        positions = {pos: i for i, (_, pos) in enumerate(p.original)}

        def statements(items):
            for x in items:
                yield positions[x.pos]
                if x.op in ("if", "while", "loop"):
                    yield from statements(x.args[1])
                    yield from statements(x.args[2])

        sites = [i for _, _, _, body in p.functions.values() for i in statements(body)]
        assert len(sites) == len(p.ends)
        failures = [
            p.heads[-1][0] if p.heads else 0,
            p.spans[-1][0] if p.spans else 0,
            sites[-1] if sites else 0,
            positions[p.roots[-1][2].pos] if m else 0,
            p.deepest,
            0,
        ]
        for j, k in enumerate(caps):
            if k:
                fewer = caps.copy()
                fewer[j] -= 1
                self.send(s, (9, failures[j], 0, False), None, fewer)

    def deep(self, depth):
        s = "fn f() {" + "loop {" * depth + "break" + "}" * (depth + 1)
        p = v.Parser(s)
        try:
            p.parse()
        except RecursionError:
            print("reference recursion limit", depth, flush=True)
        end = 7 + 3 * depth
        assert p.items[end][0] == "\n" and p.items[end + 1][0] == ""
        stmts = [
            (4, 5 + 2 * i, end - 1 - i, 0, 0, 0, depth + 1, depth + 1)
            for i in range(depth)
        ]
        stmts.append((7, 5 + 2 * depth, 6 + 2 * depth, 0, 0, 0, depth + 1, depth + 1))
        self.send(
            s,
            (0, end + 1, 0, False),
            [[(1, 0, 0, 0, 4, end)], [], stmts, []],
            [1, 0, depth + 1, 0, 0, len(p.items)],
        )

    def report(self):
        self.flush()
        print(
            dict(sorted(self.count.items())),
            self.src.hexdigest(),
            self.out.hexdigest(),
            flush=True,
        )


def main():
    if not __debug__:
        raise SystemExit("use Python without -O")
    p = ArgumentParser()
    p.add_argument("--smoke", action="store_true")
    p.add_argument("--sanitize", action="store_true")
    p.add_argument("--mutate", type=int, choices=range(5))
    p.add_argument("--random", type=int, default=2000)
    p.add_argument("--seed", type=int, default=2333)
    args = p.parse_args()
    with tempfile.TemporaryDirectory() as work:
        runners = names.build(
            Path(work), args.smoke, args.sanitize, program, "program_probe.c"
        )
        audit = Audit(runners)
        if args.mutate is not None:
            cases = changes(args.mutate)
        else:
            if not args.smoke:
                for _, s in v.corpus():
                    audit.doc(s, True)
                audit.report()
            audit.doc(program(), True)
            audit.report()
            for s in examples():
                audit.doc(s, True)
            audit.deep(1024 if args.smoke else 32768)
            audit.report()
            cases = fuzz(100 if args.smoke else args.random, args.seed)
        for i, s in enumerate(cases, 1):
            audit.doc(s)
            if i % 100000 == 0:
                print(i, flush=True)
        audit.report()


if __name__ == "__main__":
    main()
