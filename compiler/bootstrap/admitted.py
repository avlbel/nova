"""Audit one-way B4 admission. Never execute generated test programs."""

from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import subprocess as sp

import driver_check as dc
from subset import Compiler, Error


class Audit:
    def __init__(self, kit):
        self.kit = kit
        self.seen = {}
        self.count = 0
        self.digest = sha256()

    def accept(self, number, raw, body):
        self.count += 1
        key = sha256(raw).digest()
        value = sha256(body).digest()
        self.digest.update(key + value)
        if key in self.seen:
            assert self.seen[key] == value
            return
        try:
            Compiler(raw.decode()).build(library=True)
        except Error as err:
            raise AssertionError(
                (number, key.hex(), err.code, err.pos, raw[:400])
            ) from err
        p = sp.run(
            ["bash", self.kit / "c11.sh", dc.FLAG],
            input=raw,
            capture_output=True,
            timeout=30,
        )
        assert not p.returncode and not p.stderr
        assert p.stdout == (self.kit / "prefix.h").read_bytes() + body
        for cc in ("gcc", "clang"):
            args = [cc, "-std=c11", "-pedantic-errors", "-fsyntax-only", "-x", "c", "-"]
            result = sp.run(args, input=p.stdout, capture_output=True, timeout=30)
            assert result.returncode == 0, (number, key.hex(), cc, result.stderr[:500])
        self.seen[key] = value

    def summary(self):
        return self.count, len(self.seen), self.digest.hexdigest()


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("kit", type=Path)
    opt.add_argument("--before", type=Path, required=True)
    opt.add_argument(
        "--group",
        type=int,
        choices=range(6),
        help="0 for the random suite, then 1..5 for --change 0..4",
    )
    args = opt.parse_args()
    check = Audit(args.kit)
    exe = args.kit / "emit"
    dc.directed(exe)
    for group in range(6) if args.group is None else [args.group]:
        print("group", group, flush=True)
        change = None if group == 0 else group - 1
        dc.compare(exe, 10000, change, args.before, accepted=check.accept)
        print("cumulative accepted unique sha256", *check.summary(), flush=True)
