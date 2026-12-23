"""B4 batch protocol. Only source and two limits travel to the Nova program."""

from argparse import ArgumentParser
from collections import Counter
import hashlib
from pathlib import Path
import struct
import subprocess as sp
import tempfile

import bind_samples as samples
from bind_ref import Reference, Outside
import names_check
import program_check
import verify as v

REQ = struct.Struct("<3Q")
OUT = struct.Struct("<4Q")


def program():
    return program_check.program() + (v.HERE / "bind.nova").read_text()


def execute(runners, batch):
    data = bytearray()
    for s, limit, space in batch:
        raw = s.encode()
        data.extend(REQ.pack(len(raw), limit, space))
        data.extend(raw)
    result = None
    for name, binary in runners.items():
        p = sp.run([binary], input=data, capture_output=True, timeout=90)
        assert not p.returncode and not p.stderr, (name, p.returncode, p.stderr[:600])
        if result is None:
            result = p.stdout
        else:
            assert p.stdout == result, (name, "different binding table")
    return data, result


def unpack(raw, count):
    offset = 0
    for _ in range(count):
        status, at, n, high = OUT.unpack_from(raw, offset)
        offset += OUT.size
        targets = struct.unpack_from(f"<{n}Q", raw, offset)
        offset += n * 8
        yield status, at, targets, high
    assert offset == len(raw)


class Audit:
    def __init__(self, runners):
        self.runners = runners
        self.queue = []
        self.size = 0
        self.src = hashlib.sha256()
        self.out = hashlib.sha256()
        self.tally = Counter()

    def flush(self):
        if not self.queue:
            return
        batch = [(s, n, w) for s, n, w, *_ in self.queue]
        data, raw = execute(self.runners, batch)
        self.src.update(data)
        self.out.update(raw)
        for (s, limit, space, want, expected, peak), row in zip(
            self.queue, unpack(raw, len(batch)), strict=True
        ):
            status, at, got, high = row
            self.tally["status" + str(status)] += 1
            assert status == want and high <= space, (
                s[:200],
                row[:2],
                want,
                limit,
                space,
            )
            if status == 0:
                assert at + 1 == len(got) == len(expected)
                if expected != got:
                    i = next(i for i, x in enumerate(got) if x != expected[i])
                    raise AssertionError((s[:180], i, got[i], expected[i]))
            else:
                assert not got
            if peak is not None:
                peak.append(high)
        self.size = 0
        self.queue.clear()

    def send(self, s, limit, space, status, targets=(), peak=None):
        self.size += len(s)
        self.queue.append((s, limit, space, status, targets, peak))
        if self.size >= 300000 or len(self.queue) >= 512:
            self.flush()

    def doc(self, s, limits=False):
        self.tally["sources"] += 1
        try:
            ref = Reference(s)
        except Outside:
            n = len(v.Parser(s).items)
            self.send(s, n, n, 24)
            return
        except v.Error:
            self.tally["syntax"] += 1
            return
        n = len(ref.items)
        table = tuple(ref.targets)
        self.tally.update(ref.stats())
        self.tally["tokens"] += n
        peak = []
        self.send(s, n, n, 0, table, peak if limits else None)
        if limits:
            self.flush()
            (high,) = peak
            assert high <= n
            self.send(s, n, high, 0, table)
            for lim in sorted({0, n - 1}):
                self.send(s, lim, n, 9)
            if high:
                for space in sorted({0, high - 1}):
                    self.send(s, n, space, 9)
            return high

    def deep(self, depth):
        s = samples.deep(depth)
        items = v.Parser(s).items
        n = len(items)
        expected = [0] * n
        for word, k in (("x", 3), ("flag", 2), ("value", 2)):
            positions = [i for i, (name, _) in enumerate(items) if name == word]
            if word == "value":
                a, b, c, d = positions
                expected[a] = expected[b] = a + 1
                expected[c] = c + 1
                assert not expected[d]
            else:
                assert len(positions) == k
                for i in positions:
                    expected[i] = positions[0] + 1
        self.send(s, n, n, 0, tuple(expected))

    def report(self, label):
        self.flush()
        print(
            label,
            dict(self.tally),
            self.src.hexdigest(),
            self.out.hexdigest(),
            flush=True,
        )


def main():
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("--smoke", action="store_true")
    opt.add_argument("--sanitize", action="store_true")
    opt.add_argument("--random", type=int, default=2000)
    opt.add_argument("--seed", type=int, default=2401)
    args = opt.parse_args()
    with tempfile.TemporaryDirectory() as root:
        audit = Audit(
            names_check.build(
                Path(root), args.smoke, args.sanitize, program, "bind_probe.c"
            )
        )
        print("peak", audit.doc(program(), True))
        audit.report("self")
        if not args.smoke:
            for _, s in v.corpus():
                audit.doc(s, True)
            audit.report("corpus")
        for s in samples.directed():
            audit.doc(s, True)
        audit.deep(1024 if args.smoke else 32768)
        audit.report("limits")
        for i, s in enumerate(
            samples.generated(32 if args.smoke else args.random, args.seed), 1
        ):
            audit.doc(s)
            if i % 50000 == 0:
                audit.report(i)
        audit.report("all")


if __name__ == "__main__":
    main()
