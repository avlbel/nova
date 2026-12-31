"""Independent byte-string models and fixed inputs for the Alpha stream trials."""
from hashlib import sha256
from itertools import product
import json
import random
import re


TASKS = "SUNWR"
ESCAPES = {b"\\n": b"\n", b"\\t": b"\t", b"\\\\": b"\\"}
SIZE = 8388611


def answer(name, data):
    if name == "S":
        return re.sub(b"[\t ]+", b" ", data)
    if name == "U":
        return re.sub(rb"\\.", lambda m: ESCAPES.get(m[0], m[0]), data, flags=re.DOTALL)
    if name == "N":
        return b"%d\n" % sum(a == b for a, b in zip(data, data[1:]))
    if name == "W":
        return b"%d %d %d\n" % (data.count(b"\n"), len(data.split()), len(data))
    if name == "R":
        return data.replace(b"\r\n", b"\n")
    raise ValueError(name)


def hidden():
    yield b""
    for i in range(256):
        yield bytes([i])
    yield b"".join(bytes(t) for t in product(range(256), repeat=2))
    yield bytes(range(255, -1, -1)) * 17 + b"\x00\x00"
    for x in (b"xx", b"\\n", b"\\t", b"\\\\", b"\\", b"\t ", b" \t", b"\\\xff",
              b"\\\0", b"\\x", b"\r\n", b"\0\0"):
        yield x
    for length in (2, 9, 10, 11, 99, 100, 101, 1000, 1001, 4095, 4096, 4097, 8193, 65537):
        yield b"\xff" * length
    yield b"\t \t" * 2800
    yield b"   \r\n \t~\xff\x00  "
    yield b"\\n\\t\\\\n\\\\\\n\\\"\r\\\n\\\\\\\\n\\"
    yield b"\\n" * 3000 + b"\x00"
    for n in (16, 17, 18, 4095, 4096, 4097, 8191, 8192, 8193):
        for bridge in (b" \t \t", b"\\n", b"\\\\n", b"\\\0", b"\xff\xff", b"\\t", b"\r\n"):
            yield b"xy" * ((n - 1) // 2) + b"z" * ((n - 1) % 2) + bridge + b"\0 \\\\"
    yield b"." * 4095 + b"\\" + b"X" * 4096
    yield b"\\" * 4097
    yield b"\x00" * 4095 + b"\r" + b"\xff" * 4096
    yield random.Random(31104).randbytes(1048583)


def variants():
    # The first and last byte of a repeat also interact across block boundaries.
    chunk = b"Alice\t  and Bob  \x00  1234\n\r\nalpha \\\\n\\t\nhello\r\n\xff\\n   aaaaa\ttail\\"
    yield "text", (chunk * (1 + SIZE // len(chunk)))[:SIZE]
    r = random.Random(31105)
    # A mix of raw bytes, punctuation, escape runs and whitespace.
    alphabet = bytes(range(128, 256, 2)) + bytes(range(64)) + b" \t\\nt\r\n\\" * 12 + b"\0\xff\\ " * 8
    yield "binary", r.randbytes(SIZE).translate(alphabet)


def seal():
    print(json.dumps({"hidden": sum(1 for _ in hidden())}))
    for kind, data in variants():
        assert len(data) == SIZE
        digest = lambda b: [len(b), sha256(b).hexdigest()]
        obj = {t: digest(answer(t, data)) for t in TASKS}
        print(json.dumps(dict(kind=kind, source=digest(data), outputs=obj), sort_keys=True))


if __name__ == "__main__":
    seal()
