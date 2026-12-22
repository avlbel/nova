"""Differential checks against the checked-out Python lexer on a pinned corpus."""

import argparse
from collections import Counter
import hashlib
from itertools import product
import os
from pathlib import Path
import random
import re
import struct
import subprocess as sp
import sys
import tempfile
from time import monotonic

from subset import HERE, check
from syntax01 import Parser, Error

BASE = "158000d0ab390863869480bed8a3eb7c6ebb5f36"
MASK = (1 << 64) - 1
TOKEN = struct.Struct("<5Q")
HEADER = struct.Struct("<2Q")
SIZE = struct.Struct("<Q")
ALPHABET = 'a0"\\/\r\n(] =!Ж'
PARTS = (
    *ALPHABET,
    "9",
    "_",
    "\t",
    "\0",
    "🙂",
    "\u0301",
    "\u2028",
    "٢",
    "<",
    ">=",
    "->",
    "&&",
    "||",
    "=",
    "{}",
    "()",
    "[",
    "\r\n",
    "//",
    " ",
    '\\"',
    "\\\\",
)
FLAGS = ["-O2", "-std=c11", "-fPIC"]
SAN = [
    "-fsanitize=address,undefined",
    "-fno-sanitize-recover=all",
    "-fno-omit-frame-pointer",
]


def corpus():
    git = ["git", "-C", HERE.parents[1]]
    names = (
        sp.check_output([*git, "ls-tree", "-rz", "--name-only", BASE])
        .decode()
        .split("\0")
    )
    selected = [s for s in names if s.endswith(".nova")]
    assert len(selected) == 88
    # A single batch avoids depending on the state of current working files.
    data = sp.check_output(
        [*git, "cat-file", "--batch"],
        input="".join(BASE + ":" + s + "\n" for s in selected).encode(),
    )
    for name in selected:
        header, data = data.split(b"\n", 1)
        _, kind, size = header.split()
        assert kind == b"blob"
        n = int(size)
        yield name, data[:n].decode()
        assert data[n : n + 1] == b"\n"
        data = data[n + 1 :]
    assert not data
    for name in ("probe.nova", "lexer.nova"):
        yield name, (HERE / name).read_bytes().decode()


def special():
    yield from (
        "",
        "\r",
        "\n\r\n",
        "a\r\nb\tc",
        "//hi\r//\n",
        " \t//☀\r\n\n",
        '"a\\"//z"+x',
        '"a\\\\\n"',
        '"bad\\q"',
        '"\\ud800"',
        '"""\t\\',
        'x"//a\nb',
        '"abc\\"def\\"',
        '"🙂\\"я\\🌿1"123a',
        "👩‍🔬 // Ω\n",
        "\x00z#Ä",
        "٠١٢٢𝟙",
        "0.",
        "x->===!=>=<=&&|||&-/+%",
        "a//b",
        ")\n(\n",
        "(]\n[)\n",
        "((\r\n\n",
        "\ufeffa",
        "x\u2028y",
        "x\v\f",
        "fn f(v: Array<i32>=x) {}",
        'fn f(){let x = "я" @ }\n',
        "x" * 65536,
        "1" * 65536,
        "//" + "🦉" * 32768,
        '"' + "\\🌿" * 12000 + '"',
    )
    for ch in range(128):
        yield "x" + chr(ch) + "4"
    for first in ("", "(", "]", "([])", "[])", "\t"):
        for nl in ("\r\n", "\n", "\r"):
            yield first + nl + "//Ж" + nl + '"\\"🙂"!=_1' + nl
    for n in range(32):
        yield '"' + "\\" * n + '"//' + "α" * n


def short(length):
    for n in range(length + 1):
        for parts in product(ALPHABET, repeat=n):
            yield "".join(parts)


def fuzz(count, seed):
    rng = random.Random(seed)
    src = [data for _, data in corpus()]
    for i in range(count):
        chars = "".join(rng.choices(PARTS, k=rng.randrange(0, 128)))
        if i % 3 == 0:
            s = rng.choice(src)
            start = rng.randrange(len(s) + 1)
            chars = (
                s[max(0, start - 200) : start]
                + chars
                + s[start + rng.randrange(8) : start + 200]
            )
        yield chars


def oracle(text):
    """Project Python line/column to original byte offsets without normalizing CRLF."""
    result = []
    lines = re.split("(\r\n?|\n)", text)
    offset = 0
    cursor = 1
    row = lines[0]
    ascii_line = row.isascii()
    prior = 0
    for token, site in Parser(text).items:
        if site == "EOF":
            n = len(text.encode())
            result.append((n, n, 0, 0, 2))
            continue
        x, y = map(int, site.split(":"))
        while cursor < x:
            offset += len(row[prior:].encode()) + len(lines[2 * cursor - 1])
            cursor += 1
            row = lines[2 * cursor - 2]
            ascii_line = row.isascii()
            prior = 0
        assert cursor == x and prior <= y - 1
        offset += (y - 1 - prior) if ascii_line else len(row[prior : y - 1].encode())
        prior = y - 1
        if token == "\n":
            assert prior == len(row)
            width = len(lines[2 * x - 1]) if 2 * x - 1 < len(lines) else 0
            kind = 1
        else:
            assert row.startswith(token, prior)
            width = len(token.encode())
            kind = 0
        result.append((offset, offset + width, x, y, kind))
    return result


def decode(raw, items):
    words = []
    for start, end, line, col, kind in items:
        assert 0 <= start <= end <= len(raw)
        if kind == 2:
            assert start == end == len(raw) and not line and not col
            words.append(("", "EOF"))
        else:
            assert kind in (0, 1) and line and col
            token = "\n" if kind else raw[start:end].decode()
            words.append((token, f"{line}:{col}"))
    return words


def parse(parser):
    try:
        p = parser.parse()
        return ("ok", p.entities, p.records, p.functions)
    except Error as e:
        return ("error", e.pos, e.code, e.message, e.related)


def programs(root, sanitize=False, compilers=("gcc", "clang")):
    code = check((HERE / "lexer.nova").read_text())
    path = root / "lexer.c"
    sp.run(
        [
            sys.executable,
            "-S",
            HERE.parent / "nova01.py",
            "--library",
            "--emit-c",
            HERE / "lexer.nova",
            "-o",
            path,
        ],
        check=True,
    )
    assert path.read_text() == code
    runners = {}
    for cc in compilers:
        flags = FLAGS.copy()
        if sanitize:
            flags += [*SAN, "-no-pie"]
            if cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
                flags += ["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]]
        exe = root / Path(cc).name
        sp.run(
            [cc, *flags, "-I", root, HERE / "bridge.c", HERE / "probe.c", "-o", exe],
            check=True,
        )
        runners[cc] = exe
    return runners


class Audit:
    def __init__(self, runners):
        self.runners = runners
        self.totals = Counter()
        self.source = hashlib.sha256()
        self.output = hashlib.sha256()
        self.start = monotonic()

    def compare(self, inputs, *, parse_all=False, capacity=False):
        request = bytearray()
        expected = bytearray()
        entries = []

        def flush():
            for name, exe in self.runners.items():
                p = sp.run([exe], input=request, capture_output=True, timeout=60)
                assert p.returncode == 0 and not p.stderr, (
                    name,
                    p.returncode,
                    p.stderr[:600],
                )
                if p.stdout != expected:
                    for raw, at, stop, cap, _ in entries:
                        if p.stdout[at:stop] != expected[at:stop]:
                            raise AssertionError(
                                (
                                    name,
                                    raw[:200],
                                    cap,
                                    "at byte",
                                    at,
                                    expected[at:stop][:96].hex(),
                                    p.stdout[at:stop][:96].hex(),
                                )
                            )
                    raise AssertionError((name, len(p.stdout), len(expected)))
                if parse_all:
                    for raw, at, stop, cap, answer in entries:
                        if answer is None:
                            continue
                        body = p.stdout[at + SIZE.size : stop]
                        tokens = decode(raw, TOKEN.iter_unpack(body))
                        parser = Parser("")
                        parser.items = tokens
                        assert parse(parser) == answer, (name, raw[:120])
            self.source.update(request)
            self.output.update(expected)
            entries.clear()
            request.clear()
            expected.clear()

        for text in inputs:
            raw = text.encode()
            items = oracle(text)
            n = len(items)
            assert n <= len(raw) + 2
            answer = None
            if parse_all:
                original = Parser(text)
                assert original.items == decode(raw, items)
                answer = parse(original)
                self.totals[answer[0]] += 1
            self.totals["cases"] += 1
            self.totals["tokens"] += n
            packed = b"".join(TOKEN.pack(*row) for row in items)
            caps = {n}
            if capacity:
                caps.update((0, n - 1, len(raw) + 2))
            for cap in sorted(caps):
                request.extend(HEADER.pack(len(raw), cap))
                request.extend(raw)
                at = len(expected)
                expected.extend(SIZE.pack(n if n <= cap else MASK))
                expected.extend(packed[: cap * TOKEN.size])
                entries.append(
                    (raw, at, len(expected), cap, answer if cap == n else None)
                )
                self.totals["requests"] += 1
            if len(entries) >= 8192 or len(expected) > 4_000_000:
                flush()
            if self.totals["cases"] % 1000000 == 0:
                print(
                    self.totals["cases"], round(monotonic() - self.start, 1), flush=True
                )
        if entries:
            flush()

    def report(self):
        print(
            dict(self.totals),
            "input",
            self.source.hexdigest(),
            "output",
            self.output.hexdigest(),
            flush=True,
        )


def main():
    if not __debug__:
        raise SystemExit("use Python without -O")
    p = argparse.ArgumentParser()
    p.add_argument("--sanitize", action="store_true")
    p.add_argument(
        "--smoke", action="store_true", help="no Git or second compiler needed"
    )
    p.add_argument("--length", type=int, default=3)
    p.add_argument("--random", type=int, default=3000)
    p.add_argument("--seed", type=int, default=2201)
    args = p.parse_args()
    with tempfile.TemporaryDirectory() as work:
        if args.smoke:
            audit = Audit(programs(Path(work), args.sanitize, ("cc",)))
            audit.compare(
                (
                    (HERE / name).read_bytes().decode()
                    for name in ("probe.nova", "lexer.nova")
                ),
                parse_all=True,
                capacity=True,
            )
            audit.compare(special(), parse_all=True, capacity=True)
            audit.compare(short(2))
            audit.report()
            return
        runners = programs(Path(work), args.sanitize)
        audit = Audit(runners)
        audit.compare((s for _, s in corpus()), parse_all=True, capacity=True)
        audit.compare(special(), parse_all=True, capacity=True)
        audit.report()
        audit.compare(short(args.length))
        audit.compare(fuzz(args.random, args.seed))
        audit.report()


if __name__ == "__main__":
    main()
