"""B3. Compare every B1 quote token with the actual Python expression parser."""

from argparse import ArgumentParser
from itertools import chain
from pathlib import Path
import random
import struct
import tempfile

import fields_check as f
import headers_check as h
import names_check as names
import verify as v


def program():
    return f.program() + (v.HERE / "literals.nova").read_text()


def oracle(word, pos):
    p = v.Parser("")
    p.items = [(word, pos), ("", "EOF")]
    try:
        node = p.expr()
    except v.Error as err:
        assert (err.code, err.pos, err.message, err.related, p.i) == (
            "E_SYNTAX",
            pos,
            "invalid UTF-8 string literal",
            (),
            0,
        )
        return False, b""
    assert (node.op, node.pos, p.i) == ("string", pos, 1)
    (data,) = node.args
    assert isinstance(data, bytes)
    return True, data


def examples():
    yield program()
    yield h.program()
    yield from v.special()
    for payload in (
        "é",
        "🙂",
        "𝄞",
        "a\x00b",
        "a\rb",
        "a\tb",
        r"\"\\\/\b\f\n\r\t",
        r"\uD7FF",
        r"\uE000",
        r"\u0000",
        r"\u007F",
        r"\ud800\udc00",
        r"\uDBFF\uDFFF",
        r"\ud800\ud800",
        r"\udc00\udfff",
        r"\uD800\\uDC00",
        r"\uD800x\uDC00",
        r"\uD800\uDC0",
        r"\udf",
        r"\xFF",
        r"\u+012",
        r"\u0０00",
        r"\uD800\uZZZZ",
        "\\",
        "",
        '"',
    ):
        yield 'x "α' + payload + 'ω" //ignore"\r\n"' + payload + '"\t"ok"'
    yield '"' + ("𝄞я\\u0000" * 16384) + '"'
    yield '"' + ("x" * 262144) + r'\ud800"'


def all_scalars():
    for cp in range(0x110000):
        if not 0xD800 <= cp <= 0xDFFF:
            yield '"' + chr(cp) + '"'
    for u in range(65536):
        yield f'"\\u{u:04X}"'
    for high in range(0xD800, 0xDC00):
        for low in range(0xDC00, 0xE000):
            yield f'"\\u{high:04x}\\u{low:04X}"'


def fuzz(count, seed):
    rng = random.Random(seed)
    alphabet = list('"\\/\r\n\t\x00\x1fб🐍u09AF?') + [
        r"\u",
        r"\\",
        r"\/",
        r"\b",
        r"\"",
        r"\0",
        r"\n",
    ]
    for _ in range(count):

        def unit():
            if rng.randrange(3):
                return rng.choice(alphabet)
            return "\\u%04x" % rng.choice(
                (rng.randrange(65536), rng.randrange(0xD800, 0xE000))
            )

        s = "".join(unit() for _ in range(rng.randrange(18)))
        yield ('"' + s + r'" "\u0041"') if rng.randrange(2) else '"' + s + '"'


class Audit(f.Audit):
    def doc(self, s):
        raw = s.encode()
        self.raw.extend(v.SIZE.pack(len(raw)))
        self.raw.extend(raw)
        self.count["files"] += 1
        for i, (word, pos) in enumerate(v.Parser(s).items):
            if not word.startswith('"'):
                continue
            ok, data = oracle(word, pos)
            line, column = map(int, pos.split(":"))
            self.count["valid" if ok else "invalid"] += 1
            self.count["bytes"] += len(data)
            at = len(self.expected)
            self.expected.extend(f.STEP.pack(i, line, column, ok, len(data)))
            self.expected.extend(struct.pack(f"<{len(data)}Q", *data))
            self.spans.append((s, i, at, len(self.expected)))
        if len(self.spans) >= 4096 or len(self.raw) > 4000000:
            self.flush()


def main():
    if not __debug__:
        raise SystemExit("use Python without -O")
    p = ArgumentParser()
    p.add_argument("--smoke", action="store_true")
    p.add_argument("--sanitize", action="store_true")
    p.add_argument("--unicode", action="store_true")
    p.add_argument("--random", type=int, default=2000)
    p.add_argument("--seed", type=int, default=2287)
    args = p.parse_args()
    with tempfile.TemporaryDirectory() as work:
        runners = names.build(
            Path(work), args.smoke, args.sanitize, program, "literals_probe.c"
        )
        audit = Audit(runners)
        if args.unicode:
            cases = all_scalars()
        else:
            if not args.smoke:
                for _, s in v.corpus():
                    audit.doc(s)
                audit.report()
            cases = chain(
                examples(), fuzz(100 if args.smoke else args.random, args.seed)
            )
        for i, s in enumerate(cases, 1):
            audit.doc(s)
            if i % 100000 == 0:
                print(i, flush=True)
        audit.report()


if __name__ == "__main__":
    main()
