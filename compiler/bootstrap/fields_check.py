"""Differential checks of the B2/B3 field list consumer, including error cursors."""

from argparse import ArgumentParser
from collections import Counter
import hashlib
from pathlib import Path
import random
import struct
import subprocess as sp
import tempfile
import unicodedata

import names_check as names
import verify as v
from syntax01 import reserved, generic, simple

REQ = struct.Struct("<4Q")
LIST = struct.Struct("<2Q")
STEP = struct.Struct("<5Q")
FIELD = struct.Struct("<3Q")


def program():
    return names.program() + (v.HERE / "fields.nova").read_text()


class Collect(v.Parser):
    def fields(self, stop, record=False):
        self.starts.append((self.i, record))
        return super().fields(stop, record)


class Reference(v.Parser):
    def typ(self):
        begin = self.i
        outer = self.level == 0
        self.level += 1
        value = super().typ()
        self.level -= 1
        if outer:
            self.spans.append((begin - 2, begin, self.i))
        return value


def canonical(items, lo, hi):
    return "".join(
        "mut " if w == "mut" else str(int(w)) if w.isdecimal() else w
        for w, _ in items[lo:hi]
    )


def failure(p, err, items, declarations):
    assert not err.related
    if err.code == "E_RANGE_TYPE":
        (first,) = [i for i in range(p.i) if items[i][1] == err.pos]
        assert items[first][0] == "int"
        return {"expected usize bound": 10, "empty integer range": 11}[
            err.message
        ], first
    assert err.code == "E_SYNTAX" and err.pos == items[p.i][1]
    if err.message == "expected name":
        return 1, 0
    if err.message == "duplicate " + items[p.i - 1][0]:
        (first,) = [k for k in declarations if items[k][0] == items[p.i - 1][0]]
        return 2, first
    if err.message == "unexpected end":
        return 12, 0
    expected = {3: ":", 4: "<", 5: ">", 6: "\n", 7: ",", 13: ".", 14: "]"}
    (status,) = [
        num
        for num, word in expected.items()
        if err.message == f"expected {word!r}, got {p.tok!r}"
    ]
    return status, 0


def reference(items, start, record):
    p = Reference("")
    p.items = items.copy()
    p.i = start
    p.level = 0
    p.spans = []
    first = 0
    try:
        table = p.fields("}" if record else ")", record)
    except v.Error as err:
        status, first = failure(p, err, items, (k for k, _, _ in p.spans))
    else:
        status = 0
        # The same spans must reconstruct the Python type strings and order.
        recovered = [
            (
                items[k][0],
                canonical(items, lo, hi),
            )
            for k, lo, hi in p.spans
        ]
        assert recovered == list(table.items()), (table, recovered)
    split = items[p.i][0] != p.tok
    if split:
        assert items[p.i][0] == ">=" and p.tok == "=" and status in (5, 6, 7)
    return (status, p.i, first, split), p.spans if not status else []


def bounds():
    for value in (0, 1, 9, 10, 2**32 - 1, 2**63, 2**64 - 2, 2**64 - 1, 2**64):
        for size in (1, 100, 101):
            yield str(value).zfill(size)
    yield from (
        "",
        " ",
        "0x1",
        "3_9",
        "9" * 65536,
        "-1",
        "+0",
        "é",
        "²",
        "٣",
        "𐒠",
        "９",
        "𝟟",
        "12٣",
        "٤٥",
        "Ⅳ",
        "0+1",
        "🙂",
    )


def ranges():
    for token in bounds():
        yield f"fn f(a: int[{token}..18446744073709551615]) {{}}"
        yield f"struct S {{ a: &mut Array<int[0..{token}]> }}"
    for tail in (
        "",
        "1",
        "1.",
        "1..",
        "1..0",
        "1..0>",
        "1..0]",
        "3.1]",
        "1...2]",
        "0//x\n..1]",
        "0..1]?",
        "0..1]>=",
        "bogus, a:42",
    ):
        yield "fn f(a: int[" + tail
        yield "struct S { a: Store<int[" + tail + ">= }"
    yield "fn f(t: int[1..3], t: int[-1..0]) {}"
    yield "fn f(t: int[2..1], t: int[-1..0]) {}"


def decimal_cases():
    print("Unicode", unicodedata.unidata_version, flush=True)
    for cp in range(128, 0x110000):
        if chr(cp).isdecimal():
            for n in (cp - 1, cp, cp + 1):
                yield f"fn f(x: int[{chr(n)}..{unicodedata.decimal(chr(cp))}]) {{}}"
                yield f"fn f(x: int[{unicodedata.decimal(chr(cp))}..{chr(n)}]) {{}}"


def examples():
    yield from ranges()
    yield "fn f() {}\nstruct S {}\nentity E { k: usize }\nfn g(k: i32) {}"
    yield "struct S { a:i32 }\nstruct T {a:i32\n a a: bool}\n"
    yield "fn a(x:A,y:B){}\r\nfn b(x:i32, x, x: bool) {}"
    for t in sorted(reserved | {"int", "Thing", "_", "tag9", "🐢", "0", ""}):
        yield f"fn f({t}: i32) {{}}"
        yield f"struct T {{ tag: {t} }}"
    for t in (
        "?",
        "&",
        "&mut",
        "&&",
        "Array<Tag>",
        "&mut Array<&Store<Row>>",
        "Link<Row?>",
        "& String?",
        "Array<Thing>=",
        "Store<Link<Row>=>",
        "int[1..3]",
        "int[3..1]",
        "Array<int[0..1]>",
        "Array<",
        "Array<>",
        "Pool<X??>",
        "Pool<Store<Y>>?",
        "bool?",
        "& mut & mut X",
        "Z[1]",
        '""',
    ):
        yield f"fn f(a:{t}) {{}}"
        yield f"struct S {{ a:{t} }}"
    for tail in (
        "a,",
        "a:",
        "a:i32,",
        "a:i32,a,",
        "x:i32 x",
        "x:usize\n\nx",
        "z:Z,)",
        "x:X\n// ok\r\ny:Y",
        "x:X\nx:Y\nx:Z",
        "x: i32//inside\r\ny: &Z",
        "a:bool\nb: i32",
        "x: int[",
        "",
    ):
        yield "fn f(" + tail
        yield "struct S {" + tail
    yield "fn f(" + ",".join(f"x{i}: &mut Array<Thing>" for i in range(4096)) + ") {}"


def fuzz(count, seed):
    rng = random.Random(seed)
    types = sorted(
        simple | {"String", "X", "A?", "Tag", "int", "int[0..99]", "void", "fn"}
    )
    words = sorted(reserved) + ["a", "b", "a", "v", "xy9", "_", "🙂", "0"]
    punct = [
        ",",
        " ",
        ":",
        ")",
        "}",
        ">=",
        "?",
        "//tag\n",
        "'",
        '"',
        "\n",
        "\r\n",
        "(",
        "]",
        "&",
        "mut",
        "<",
        ">",
    ]
    gens = sorted(generic)
    nums = [w for w in bounds() if len(w) <= 101]
    for i in range(count):
        record = bool(i % 2)
        start, end, sep = (
            ("struct S {", "}", "\n") if record else ("fn f(", ") {}", ",")
        )
        fields = []
        for j in range(rng.randrange(7)):
            k = rng.choice(words) if rng.randrange(3) == 0 else f"x{rng.randrange(8)}"
            t = rng.choice(types)
            if rng.randrange(3) == 0:

                def number():
                    if rng.randrange(2):
                        return rng.choice(nums)
                    return str(rng.getrandbits(rng.choice((4, 32, 63, 64, 65))))

                t = f"int[{number()}..{number()}]"
            for _ in range(rng.randrange(5)):
                if rng.randrange(2):
                    t = rng.choice(gens) + "<" + t + ">"
                else:
                    t = rng.choice(("& ", "&mut ")) + t
            fields.append(k + ": " + t)
        body = sep.join(fields) + end
        if rng.randrange(3) != 0:
            at = rng.randrange(len(body) + 1)
            body = body[:at] + rng.choice(punct + words) + body[at + rng.randrange(5) :]
        yield start + body


class Audit:
    def __init__(self, runners):
        self.runners = runners
        self.count = Counter()
        self.src = hashlib.sha256()
        self.out = hashlib.sha256()
        self.raw = bytearray()
        self.expected = bytearray()
        self.spans = []

    def flush(self):
        if not self.spans:
            return
        for key, exe in self.runners.items():
            p = sp.run([exe], input=self.raw, capture_output=True, timeout=60)
            assert not p.returncode and not p.stderr, (
                key,
                p.returncode,
                p.stderr[:600],
            )
            if p.stdout != self.expected:
                for source, start, at, end in self.spans:
                    if p.stdout[at:end] != self.expected[at:end]:
                        raise AssertionError(
                            (
                                key,
                                source[:240],
                                start,
                                STEP.unpack_from(self.expected, at),
                                STEP.unpack_from(p.stdout, at),
                            )
                        )
                raise AssertionError("excess data")
        self.src.update(self.raw)
        self.out.update(self.expected)
        self.spans.clear()
        self.raw.clear()
        self.expected.clear()

    def send(self, s, groups, limit, space):
        raw = s.encode()
        self.raw.extend(REQ.pack(len(raw), len(groups), limit, space))
        self.raw.extend(raw)
        for start, record, step, spans in groups:
            offset = len(self.expected)
            self.raw.extend(LIST.pack(start, record))
            self.expected.extend(STEP.pack(*step, len(spans)))
            for row in spans:
                self.expected.extend(FIELD.pack(*row))
            self.spans.append((s, start, offset, len(self.expected)))
        self.count["calls"] += 1
        if len(self.spans) >= 4096 or len(self.raw) > 4000000:
            self.flush()

    def doc(self, s, limits=False):
        p = Collect(s)
        original = p.items.copy()
        p.starts = []
        try:
            p.parse()
        except v.Error:
            pass
        self.count["documents"] += 1
        groups = []
        for start, record in p.starts:
            step, spans = reference(original, start, record)
            self.count[f"status{step[0]}"] += 1
            self.count["fields"] += len(spans)
            groups.append((start, record, step, spans))
            if limits:
                self.send(
                    s,
                    [(start, record, (9, start, 0, False), [])],
                    len(original),
                    len(original) - 1,
                )
                if spans:
                    self.send(
                        s,
                        [(start, record, (9, spans[-1][0], 0, False), [])],
                        len(spans) - 1,
                        len(original),
                    )
            if step[0] != 0:
                self.send(s, groups, len(original), len(original))
                groups = []
        if groups:
            self.send(s, groups, sum(len(f) for _, _, _, f in groups), len(original))

    def deep(self, depth):
        s = "fn f(x: " + "Array<" * depth + "X" + ">" * depth + ") {}"
        p = v.Parser(s)
        try:
            p.parse()
        except RecursionError:
            print("reference recursion limit", depth, flush=True)
        end = 6 + 3 * depth
        assert p.items[end][0] == ")"
        self.send(
            s, [(3, False, (0, end + 1, 0, False), [(3, 5, end)])], 1, len(p.items)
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
    p.add_argument("--unicode", action="store_true", help="check all non-ASCII scalars")
    p.add_argument("--random", type=int, default=3000)
    p.add_argument("--seed", type=int, default=2251)
    args = p.parse_args()
    with tempfile.TemporaryDirectory() as work:
        runners = names.build(
            Path(work), args.smoke, args.sanitize, program, "fields_probe.c"
        )
        audit = Audit(runners)
        if args.unicode:
            print("Unicode", unicodedata.unidata_version, flush=True)
            for cp in range(128, 0x110000):
                if not 0xD800 <= cp <= 0xDFFF:
                    audit.doc(f"fn f(a: int[{chr(cp)}..9]) {{}}")
            audit.report()
            return
        if not args.smoke:
            for _, s in v.corpus():
                audit.doc(s, True)
            audit.report()
            for s in decimal_cases():
                audit.doc(s)
        audit.doc(program(), True)
        for s in examples():
            audit.doc(s, True)
        audit.deep(1024 if args.smoke else 32768)
        audit.report()
        for i, s in enumerate(fuzz(100 if args.smoke else args.random, args.seed)):
            audit.doc(s)
            if (i + 1) % 100000 == 0:
                print(i + 1, flush=True)
        audit.report()


if __name__ == "__main__":
    main()
