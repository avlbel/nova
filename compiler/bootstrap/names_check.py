"""B2. Compare the output of the Nova token and name passes with a Python dict."""

from argparse import ArgumentParser
from collections import Counter
import hashlib
from itertools import product, chain
import os
from pathlib import Path
import random
import re
import struct
import subprocess as sp
import sys
import tempfile

import verify as v

HEAD = struct.Struct("<3Q")
WORD = re.compile(r"[a-zA-Z_][a-zA-Z_0-9]*")
ALPHA = 'ab01_ "\n'


def program():
    return "".join((v.HERE / name).read_text() for name in ("lexer.nova", "names.nova"))


def hashed(s):
    # Only for constructing inputs. The oracle below does not use this function.
    h = 1
    for b in s.encode("ascii"):
        h = (h * 251 + b) % 16777213
    return h


def collision():
    choices = random.Random(2224)
    seen = {}
    for _ in range(50000):
        w = "x" + str(choices.getrandbits(52))
        old = seen.setdefault(hashed(w), w)
        if old != w:
            return old, w
    raise AssertionError("no collision")


def samples():
    yield program()
    yield "fn same(same: i32) -> i32 { return same }\nfn two(same: bool) {}"
    yield 'A a A a _ __ _1 _ // abc\r\n"tag" tag tag 🙂fooébar'
    yield "a b b a c c a b"
    yield "1_2_3_4_2_1_1x"
    yield "x" * 65536 + " " + "x" * 65535 + " " + "x" * 65536
    yield "x " * 16384
    a, b = collision()
    assert a != b and hashed(a) == hashed(b)
    yield " ".join((a, b, b, a, b, a))
    # A full table with a single initial bucket, including wraparound.
    same = []
    for i in range(200000):
        word = f"tag_{i}"
        if hashed(word) % 128 == 127:
            same.append(word)
            if len(same) == 128:
                break
    assert len(same) == 128
    yield " ".join(same + same[::-1])
    rng = random.Random(2243)
    for count in (1, 2, 7, 32, 257, 4096):
        words = [f"name_{i}" for i in range(count)]
        rng.shuffle(words)
        yield " ".join(words + rng.choices(words, k=count))
    yield from v.special()


def generated(length, count, seed):
    for n in range(length + 1):
        for row in product(ALPHA, repeat=n):
            yield "".join(row)
    yield from v.fuzz(count, seed)
    rng = random.Random(seed)
    for _ in range(count):
        size = rng.randint(1, 48)
        words = [rng.choice("abZ_") + str(rng.randrange(99)) for _ in range(size)]
        yield "".join(
            w + rng.choice((" ", "\n", "[]", "==", "/", "//x\r", "(", ")", "🙂"))
            for w in rng.choices(words, k=rng.randrange(96))
        )


def oracle(source):
    table = {}
    codes = []
    first = []
    for i, (word, _) in enumerate(v.Parser(source).items):
        code = 0
        if WORD.fullmatch(word):
            code = table.setdefault(word, i + 1)
            if code == i + 1:
                first.append(i)
        codes.append(code)
    return codes, first


def build(root, smoke, sanitize, component=program, probe="names_probe.c"):
    src = root / "b2.nova"
    src.write_text(component())
    base = v.check(src.read_text())
    out = {}
    for mode in ("plain", "ir"):
        target = root / "lexer.c"
        args = ["--opt-ir"] if mode == "ir" else []
        sp.run(
            [
                sys.executable,
                "-S",
                v.HERE.parent / "nova01.py",
                "--library",
                "--emit-c",
                *args,
                src,
                "-o",
                target,
            ],
            check=True,
        )
        if mode == "plain":
            assert target.read_text() == base
        for cc in ("cc",) if smoke else ("gcc", "clang"):
            name = cc + "-" + mode
            flags = v.FLAGS.copy()
            if sanitize:
                flags += [*v.SAN, "-no-pie"]
                if cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
                    flags += ["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]]
            out[name] = root / name
            sp.run(
                [cc, *flags, "-I", root, v.HERE / probe, "-o", out[name]],
                check=True,
            )
    return out


class Audit:
    def __init__(self, runners):
        self.runners = runners
        self.totals = Counter()
        self.source = hashlib.sha256()
        self.codes = hashlib.sha256()

    def compare(self, examples, limits):
        buf = bytearray()
        expected = bytearray()
        offsets = []

        def flush():
            for key, exe in self.runners.items():
                p = sp.run([exe], input=buf, capture_output=True, timeout=60)
                assert p.returncode == 0 and not p.stderr, (
                    key,
                    p.returncode,
                    p.stderr[:600],
                )
                if p.stdout != expected:
                    for case, start, end, limit, k in offsets:
                        if p.stdout[start:end] != expected[start:end]:
                            raise AssertionError(
                                (
                                    key,
                                    case[:160],
                                    limit,
                                    k,
                                    expected[start : start + 48],
                                    p.stdout[start : start + 48],
                                )
                            )
                    raise AssertionError((key, "extra bytes"))
            self.source.update(buf)
            self.codes.update(expected)
            buf.clear()
            expected.clear()
            offsets.clear()

        for text in examples:
            ids, first = oracle(text)
            n = len(ids)
            names = len(first)
            raw = text.encode()
            self.totals["cases"] += 1
            self.totals["names"] += names
            self.totals["tokens"] += n
            packed = struct.pack(f"<{n}Q", *ids)
            pairs = {(n, n)}
            if limits:
                pairs.update(
                    (
                        (0, n),
                        (n - 1, n),
                        (n, 0),
                        (n, names),
                        (n, max(0, names - 1)),
                        (len(raw) + 2, n),
                    )
                )
            else:
                pairs.add((n, names if self.totals["cases"] % 2 else max(0, names - 1)))
            for limit, k in sorted(pairs):
                used = 0 if limit < n else (n if k >= names else first[k])
                buf.extend(HEAD.pack(len(raw), limit, k))
                buf.extend(raw)
                at = len(expected)
                expected.extend(HEAD.pack(n, used == n, used))
                expected.extend(packed[: used * 8])
                offsets.append((text, at, len(expected), limit, k))
                self.totals["ok" if used == n else "rejected"] += 1
            if len(offsets) >= 8192 or len(expected) > 4000000 or len(buf) > 4000000:
                flush()
            if self.totals["cases"] % 1000000 == 0:
                print(self.totals["cases"], flush=True)
        if offsets:
            flush()
        print(
            dict(self.totals),
            self.source.hexdigest(),
            self.codes.hexdigest(),
            flush=True,
        )


def main():
    if not __debug__:
        raise SystemExit("use Python without -O")
    p = ArgumentParser()
    p.add_argument("--smoke", action="store_true")
    p.add_argument("--sanitize", action="store_true")
    p.add_argument("--length", type=int, default=3)
    p.add_argument("--random", type=int, default=3000)
    p.add_argument("--seed", type=int, default=2244)
    a = p.parse_args()
    with tempfile.TemporaryDirectory() as work:
        audit = Audit(build(Path(work), a.smoke, a.sanitize))
        real = () if a.smoke else (s for _, s in v.corpus())
        audit.compare(chain(real, samples()), True)
        if not a.smoke:
            audit.compare(generated(a.length, a.random, a.seed), False)


if __name__ == "__main__":
    main()
