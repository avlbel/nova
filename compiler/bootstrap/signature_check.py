"""B4 signature representations against canonical Python and B0 membership."""

from argparse import ArgumentParser
from collections import Counter
import hashlib
from itertools import chain
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess as sp
import sys
import tempfile

import bind_use
import host
import names_check
import order_check
import signature_ref as ref
import subset
import verify as v

PAIR = struct.Struct("<2Q")
HEAD = struct.Struct("<3Q")


def program():
    return order_check.program() + (v.HERE / "signature.nova").read_text()


class Audit:
    ask = bind_use.Trial.ask
    close = bind_use.Trial.close

    def __init__(self, root, smoke, sanitize):
        self.runners = names_check.build(
            root, smoke, sanitize, program, "signature_probe.c"
        )
        self.batch = []
        self.pending = 0
        self.stats = Counter()
        self.inputs = hashlib.sha256()
        self.outputs = hashlib.sha256()
        self.semantic = hashlib.sha256()
        self.children = []
        for key in ("stock", "decode"):
            folder = root / key
            host.build(folder, None)
            for name in ("bind_child.py", "signature_child.py"):
                shutil.copyfile(v.HERE / name, folder / name)
            self.children.append(
                sp.Popen(
                    [sys.executable, "-S", "signature_child.py", key],
                    cwd=folder,
                    stdin=sp.PIPE,
                    stdout=sp.PIPE,
                    text=True,
                    env=dict(os.environ, PYTHONHASHSEED="0"),
                )
            )

    def control(self):
        for s, slot, replacement, code in [
            ("fn f(x:&mut Array<i32>){x.push(0)}", 0, (1, 1), "E_MUT"),
            (
                "struct A{x:i32}\nstruct B{x:i32}\nfn f(a:A)->A{return a}",
                5,
                None,
                "E_TYPE",
            ),
        ]:
            p = ref.Expected(s)
            p.types[slot] = replacement or (0, 5 + p.sites["B"])
            a, b = self.ask(s, [list(p.sites.values()), p.types])
            assert all(x[0] == "ok" for x in a), a
            assert all(x[0] == code for x in b), b

    def consume(self, s, p, types):
        try:
            subset.check(s)
        except subset.Outside as exc:
            self.stats["outside"] += 1
            if p.reason:
                assert p.reason == str(exc), (s[:180], p.reason, exc)
            else:
                assert not any(
                    x in str(exc)
                    for x in ("non-scalar field", "signature of", "entity")
                )
        except v.Error:
            self.stats["language_error"] += 1
        else:
            self.stats["b0"] += 1
            assert not p.reason
        if not p.status:
            a, b = self.ask(s, [list(p.sites.values()), types])
            assert a == b, (s[:180], a, b)
            self.stats["checked"] += 1
            self.stats["accepted"] += int(a[0][0] == "ok")
            self.semantic.update(json.dumps(a).encode() + b"\n")

    def add(self, s, limits=False, consume=True):
        self.stats["sources"] += 1
        try:
            p = ref.Expected(s)
        except v.Error:
            self.stats["syntax"] += 1
            return
        assert p.slots <= len(p.tree.original)
        self.batch.append((s, p, p.slots, consume))
        self.pending += len(s)
        if limits and p.slots:
            for n in sorted({0, p.slots - 1}):
                self.batch.append((s, p, n, False))
                self.pending += len(s)
        if len(self.batch) >= 256 or self.pending > 250000:
            self.flush()

    def flush(self):
        if not self.batch:
            return
        data = bytearray()
        for s, _, n, _ in self.batch:
            raw = s.encode()
            data.extend(PAIR.pack(len(raw), n))
            data.extend(raw)
        output = None
        for name, file in self.runners.items():
            ret = sp.run([file], input=data, capture_output=True, timeout=90)
            assert not ret.returncode and not ret.stderr, (
                name,
                ret.returncode,
                ret.stderr[:300],
            )
            assert output is None or ret.stdout == output, name
            output = ret.stdout
        self.inputs.update(data)
        self.outputs.update(output)
        offset = 0
        for s, p, n, consume in self.batch:
            status, at, size = HEAD.unpack_from(output, offset)
            offset += HEAD.size
            expected = (9, 0, 0) if n < p.slots else (p.status, p.at, len(p.types))
            assert (status, at, size) == expected, (
                s[:200],
                (status, at, size),
                expected,
            )
            self.stats["status" + str(status)] += 1
            types = list(PAIR.iter_unpack(output[offset : offset + PAIR.size * size]))
            offset += PAIR.size * size
            if not status:
                assert types == p.types, (s[:200], types[:8], p.types[:8])
                self.stats["slots"] += size
            if consume:
                self.consume(s, p, types)
        assert offset == len(output)
        self.batch.clear()
        self.pending = 0

    def report(self, name):
        self.flush()
        print(
            name,
            dict(self.stats),
            self.inputs.hexdigest(),
            self.outputs.hexdigest(),
            self.semantic.hexdigest(),
            flush=True,
        )


def main():
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("--random", type=int, default=2000)
    opt.add_argument("--seed", type=int, default=2537)
    opt.add_argument("--smoke", action="store_true")
    opt.add_argument("--sanitize", action="store_true")
    args = opt.parse_args()
    with tempfile.TemporaryDirectory() as work:
        audit = Audit(Path(work), args.smoke, args.sanitize)
        try:
            audit.control()
            audit.add(program(), True)
            audit.report("self")
            for s in ref.cases():
                audit.add(s, True)
            if not args.smoke:
                for s in chain((s for _, s in v.corpus()), ref.variants()):
                    audit.add(s, True)
            audit.report("cases")
            if not args.smoke:
                wide = "".join(
                    f"fn f{i}(a:&mut Array<R>, b:R)->R{{return b}}\n"
                    for i in range(8192)
                )
                audit.add(wide + "struct R{x:i32}", True, False)
            for i, s in enumerate(
                ref.generated(20 if args.smoke else args.random, args.seed)
            ):
                audit.add(s, False, i < 1000)
            audit.report("all")
        finally:
            audit.close()


if __name__ == "__main__":
    main()
