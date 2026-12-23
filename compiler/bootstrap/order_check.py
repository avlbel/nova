"""Differential replay of B4 dependencies, scheduling and bounded allocation."""

from argparse import ArgumentParser
from collections import Counter
import hashlib
from pathlib import Path
import struct
import tempfile

import bind_check as b
from bind_ref import Outside
import names_check
import order_ref as ref
import verify as v

REQ = struct.Struct("<4Q")
OUT = struct.Struct("<5Q")
EVENT = struct.Struct("<2Q")


def program():
    return b.program() + (v.HERE / "order.nova").read_text()


def execute(runners, requests):
    import subprocess as sp

    inp = bytearray()
    for s, limits in requests:
        data = s.encode()
        inp.extend(REQ.pack(len(data), *limits))
        inp.extend(data)
    raw = None
    for name, file in runners.items():
        p = sp.run([file], input=inp, capture_output=True, timeout=120)
        assert not p.returncode and not p.stderr, (name, p.returncode, p.stderr[:300])
        if raw is not None:
            assert raw == p.stdout, (name, "different graph")
        raw = p.stdout
    return inp, raw


def unpack(raw, requests):
    offset = 0
    for source, (h, e, vlim) in requests:
        status, at, n, m, length = OUT.unpack_from(raw, offset)
        offset += OUT.size
        assert n <= h and m <= e and length <= vlim
        ranges = edges = events = ()
        if not status:
            ranges = list(OUT.iter_unpack(raw[offset : offset + OUT.size * n]))
            offset += OUT.size * n
            edges = list(struct.unpack_from(f"<{m}Q", raw, offset))
            offset += 8 * m
            events = list(EVENT.iter_unpack(raw[offset : offset + EVENT.size * length]))
            offset += EVENT.size * length
        yield status, at, ranges, edges, events
    assert offset == len(raw)


class Audit:
    def __init__(self, runners):
        self.runners = runners
        self.queue = []
        self.size = 0
        self.stats = Counter()
        self.src = hashlib.sha256()
        self.out = hashlib.sha256()

    def flush(self):
        if not self.queue:
            return
        requests = [(s, cap) for s, cap, p, want in self.queue]
        inp, raw = execute(self.runners, requests)
        self.src.update(inp)
        self.out.update(raw)
        for (s, cap, p, want), got in zip(
            self.queue, unpack(raw, requests), strict=True
        ):
            status, at, ranges, edges, events = got
            assert status == want, (s[:100], cap, status, want)
            self.stats["status" + str(status)] += 1
            if status:
                continue
            assert at == (p.events[-1][1] if p.events and p.events[-1][0] == 3 else 0)
            assert all(
                a <= cursor <= z and parent <= len(ranges) and c in (0, 1, 2)
                for a, z, cursor, parent, c in ranges
            )
            assert [r[:2] for r in ranges] == p.starts
            assert edges == p.edges, (s[:140], edges[:16], p.edges[:16])
            assert events == p.events, (s[:140], events[:16], p.events[:16])
        self.queue.clear()
        self.size = 0

    def add(self, s, limits=False):
        self.stats["sources"] += 1
        try:
            p = ref.Schedule(s)
        except Outside:
            self.stats["conditional"] += 1
            return
        except v.Error:
            self.stats["syntax"] += 1
            return
        self.stats.update(
            functions=p.functions,
            edges=len(p.edges),
            events=len(p.events),
            distinct=p.distinct,
            cycles=int(bool(p.events and p.events[-1][0] == 3)),
        )
        exact = (len(p.starts), len(p.edges), len(p.events))
        assert max(exact) <= len(p.items)
        self.queue.append((s, exact, p, 0))
        self.size += len(s)
        if limits:
            for i, n in enumerate(exact):
                if n:
                    for low in sorted({0, n - 1}):
                        cap = (*exact[:i], low, *exact[i + 1 :])
                        self.queue.append((s, cap, p, 9))
                        self.size += len(s)
        if self.size >= 300000 or len(self.queue) >= 512:
            self.flush()

    def report(self, label):
        self.flush()
        print(
            label,
            dict(self.stats),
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
    opt.add_argument("--seed", type=int, default=2461)
    args = opt.parse_args()
    with tempfile.TemporaryDirectory() as work:
        runners = names_check.build(
            Path(work), args.smoke, args.sanitize, program, "order_probe.c"
        )
        audit = Audit(runners)
        audit.add(program(), True)
        audit.report("self")
        if not args.smoke:
            for _, s in v.corpus():
                audit.add(s, True)
            audit.report("corpus")
        for s in ref.tricky():
            audit.add(s, True)
        audit.report("cases")
        for s in ref.exhaustive():
            audit.add(s)
        audit.report("graphs")
        n = 128 if args.smoke else 16384
        for s in (ref.long_chain(n, False), ref.long_chain(n, True), ref.fan(n)):
            audit.add(s)
            audit.flush()
        audit.report("deep")
        for i, s in enumerate(
            ref.generated(20 if args.smoke else args.random, args.seed), 1
        ):
            audit.add(s)
            if i % 10000 == 0:
                audit.report(i)
        audit.report("all")


if __name__ == "__main__":
    main()
