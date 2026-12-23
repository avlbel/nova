"""B3. Compare header tables against the actual parser and its opaque-body variant."""

from argparse import ArgumentParser
from pathlib import Path
import random
import struct
import tempfile

import fields_check as f
import names_check as names
import verify as v

HEADER = struct.Struct("<6Q")


def program():
    return f.program() + (v.HERE / "headers.nova").read_text()


class Unclosed(Exception):
    pass


class Observe(v.Parser):
    def __init__(self, source, full):
        super().__init__(source)
        self.original = self.items.copy()
        self.heads = []
        self.spans = []
        self.inside = False
        self.level = 0
        self.body = 0
        self.full = full

    def typ(self):
        begin = self.i
        self.level += 1
        value = super().typ()
        self.level -= 1
        if not self.level and not self.body:
            if self.inside:
                self.spans.append((begin - 2, begin, self.i))
            else:
                self.result = begin
        return value

    def finish(self):
        self.heads.append(
            (self.site, self.first, len(self.spans), self.result, self.body, self.i)
        )

    def fields(self, stop, record=False):
        self.site = self.i - 2
        self.first = len(self.spans)
        self.inside = True
        self.result = 0
        table = super().fields(stop, record)
        self.inside = False
        if record:
            self.finish()
        return table

    def block(self):
        if self.body:
            return super().block()
        self.body = self.i
        if self.full:
            nodes = super().block()
        else:
            self.need("{")
            depth = 1
            while depth:
                if not self.tok:
                    raise Unclosed
                word = self.take()
                depth += (word == "{") - (word == "}")
            nodes = []
        self.finish()
        self.body = 0
        return nodes

    def check_tables(self):
        assert len(self.heads) == len(self.records) + len(self.functions)
        for k, lo, hi, result, body, end in self.heads:
            name = self.original[k][0]
            kind, pos = self.original[k - 1]
            assert self.original[end - 1][0] == "}"
            if body:
                assert kind == "fn" and self.original[body][0] == "{"
                p, table, ret, _ = self.functions[name]
                assert p == pos
                assert ret == (
                    f.canonical(self.original, result, body) if result else "void"
                )
            else:
                assert not result and kind in ("struct", "entity")
                assert (kind == "entity") == (name in self.entities)
                table = self.records[name]
            assert list(table.items()) == [
                (self.original[idx][0], f.canonical(self.original, a, b))
                for idx, a, b in self.spans[lo:hi]
            ]

    def reference(self):
        first = 0
        try:
            self.parse()
        except Unclosed:
            status, first = 18, self.body
        except v.Error as err:
            if self.full:
                raise
            extra = {
                f"expected {word!r}, got {self.tok!r}": code
                for code, word in ((15, "{"), (16, "("))
            }
            extra["expected fn, struct or entity"] = 17
            if err.message in extra:
                assert (
                    err.pos == self.pos and err.code == "E_SYNTAX" and not err.related
                )
                status = extra[err.message]
            else:
                group = self.spans[self.first :] if self.inside else self.heads
                status, first = f.failure(
                    self, err, self.original, (item[0] for item in group)
                )
        else:
            status = 0
            self.check_tables()
        split = self.original[self.i][0] != self.tok
        if split:
            assert (
                self.original[self.i][0] == ">="
                and self.tok == "="
                and status in (5, 6, 7, 15)
            )
        return (
            (status, self.i, first, split),
            self.heads if not status else [],
            self.spans if not status else [],
        )


def examples():
    yield from ("", "\r\n//", "fn", "struct {", "???", "x Y", "x fn", "entity Z (")
    yield 'fn f() { "}" // { }\r\nif true { g(S { x: 0 }) }\n}'
    yield "fn f() { broken }\nfn f(??"
    yield "fn f() { { } // }"
    yield "fn f(){} fn g(){}"
    yield "struct S {}\r\nfn f(x: S) -> &mut Array<S> {}\rentity T { x: S }"
    yield "fn x(x: X) { x() }\nfn y(x: Y,x: X) {}"
    yield "fn f() {} } S"
    a, b = names.collision()
    yield f"fn {a}({b}: i32) {{}}\nstruct {b} {{ {a}: bool }}"
    for first in ("struct k {}", "entity k {}", "fn k(){}"):
        for second in ("struct k { x:", "entity k", "fn k(bad)", "unknown k"):
            yield first + "\n" + second
    for result in (
        "",
        "void",
        "int[0..01]",
        "int[4..1]",
        "&mut Store<T>=",
        "Store<Link<X>=>",
        "&",
        "fn",
        "A?",
    ):
        yield "fn f() -> " + result + " {}"
    yield from f.examples()
    yield "".join(f"fn f{i}(x: int[0..1]) {{}}\n" for i in range(4096))


def fuzz(count, seed):
    rng = random.Random(seed)
    funcs = [
        "fn a() {}",
        "fn b(i: i32) -> int[0..4] {}",
        "fn f(x: &Array<X>,y: String) {}",
        "fn g(a: T) { if true { return } }",
        'fn z(){ let s = "}" }',
        "fn a() -> Store<X> {}",
    ]
    records = [
        "struct S { x: i32 }",
        "entity T { key: usize\na: S }",
        "struct f {}",
        "struct g { g: X? }",
    ]
    edits = [
        "",
        "",
        "fn ",
        "mut ",
        "}",
        "{",
        " ",
        "&&",
        "//",
        "->",
        ",",
        "x",
        "0",
        ">=",
        "é",
        "?",
        "\r\n",
        '"',
        "=",
        "[",
        "]",
        "(",
        ")",
        ":",
    ]
    for _ in range(count):
        s = rng.choice(("\r", "\n", "\r\n//x\n", "\n\n")).join(
            rng.choices(funcs + records, k=rng.randrange(1, 7))
        )
        for _ in range(rng.randrange(4)):
            i = rng.randrange(len(s) + 1)
            s = s[:i] + rng.choice(edits) + s[i + rng.randrange(6) :]
        yield s


def mutations():
    for _, s in v.corpus():
        raw = s.encode()
        for start, end, *_ in v.oracle(s):
            if start != end:
                yield (raw[:start] + raw[end:]).decode()


class Audit(f.Audit):
    def send(self, s, result, hcap, fcap, space):
        raw = s.encode()
        step, heads, fields = result
        at = len(self.expected)
        self.raw.extend(f.REQ.pack(len(raw), hcap, fcap, space))
        self.raw.extend(raw)
        self.expected.extend(HEADER.pack(*step, len(heads), len(fields)))
        for row in heads:
            self.expected.extend(HEADER.pack(*row))
        for row in fields:
            self.expected.extend(f.FIELD.pack(*row))
        self.spans.append((s, 0, at, len(self.expected)))
        self.count["calls"] += 1
        if len(self.spans) >= 2048 or len(self.raw) > 4000000:
            self.flush()

    def doc(self, s, limits=False):
        ref = Observe(s, False)
        result = ref.reference()
        step, heads, fields = result
        n = len(ref.original)
        self.count["files"] += 1
        self.count[f"status{step[0]}"] += 1
        self.count["headers"] += len(heads)
        self.count["fields"] += len(fields)
        try:
            full = Observe(s, True).reference()
        except v.Error:
            if not step[0]:
                self.count["opaque_only"] += 1
        else:
            assert full == result and not step[0]
            self.count["full_success"] += 1
            self.count["full_headers"] += len(heads)
            self.count["full_fields"] += len(fields)
        hcap, fcap = (n, n) if step[0] else (len(heads), len(fields))
        self.send(s, result, hcap, fcap, n)
        if limits:
            self.send(s, ((9, 0, 0, False), [], []), hcap, fcap, n - 1)
            if heads:
                self.send(s, ((9, heads[-1][0], 0, False), [], []), hcap - 1, fcap, n)
            if fields:
                self.send(s, ((9, fields[-1][0], 0, False), [], []), hcap, fcap - 1, n)


def main():
    if not __debug__:
        raise SystemExit("use Python without -O")
    p = ArgumentParser()
    p.add_argument("--smoke", action="store_true")
    p.add_argument("--sanitize", action="store_true")
    p.add_argument("--mutate", action="store_true")
    p.add_argument("--random", type=int, default=2000)
    p.add_argument("--seed", type=int, default=2273)
    args = p.parse_args()
    with tempfile.TemporaryDirectory() as work:
        runners = names.build(
            Path(work), args.smoke, args.sanitize, program, "headers_probe.c"
        )
        audit = Audit(runners)
        if args.mutate:
            cases = mutations()
        else:
            if not args.smoke:
                for _, s in v.corpus():
                    audit.doc(s, True)
                audit.report()
            audit.doc(program(), True)
            for s in examples():
                audit.doc(s, True)
            depth = 1024 if args.smoke else 32768
            audit.doc("fn deep() {" + "{" * depth + "}" * depth + "}", True)
            audit.report()
            cases = fuzz(100 if args.smoke else args.random, args.seed)
        for i, s in enumerate(cases, 1):
            audit.doc(s)
            if i % 100000 == 0:
                print(i, flush=True)
        audit.report()


if __name__ == "__main__":
    main()
