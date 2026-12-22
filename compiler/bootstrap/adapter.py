"""Validate CPython ownership and exact list construction using a separate process."""

from argparse import ArgumentParser
from importlib.util import module_from_spec, spec_from_file_location
from itertools import chain
from pathlib import Path
import subprocess as sp
import sys
import tempfile

import host
import verify as v


def compare(folder, length, random):
    spec = spec_from_file_location("_nova_lex", folder / host.MODULE)
    lexer = module_from_spec(spec)
    spec.loader.exec_module(lexer)
    for source, error in (
        (None, TypeError),
        (b"abc", TypeError),
        ("\ud800", UnicodeError),
    ):
        try:
            lexer.items(source)
        except error:
            pass
        else:
            raise AssertionError((source, error))
    first = lexer.items("Ж")
    first.clear()
    assert lexer.items("Ж") == v.Parser("Ж").items
    calls = total = 0
    for s in chain(
        (s for _, s in v.corpus()),
        v.special(),
        ("!" * k for k in range(256)),
        ("!" * 262144, " " * (1 << 20)),
        v.short(length),
        v.fuzz(random, 2240),
    ):
        result = lexer.items(s)
        assert result == v.Parser(s).items, (calls, s[:128])
        calls += 1
        total += len(result)
    print(calls, total, flush=True)


def main():
    if not __debug__:
        raise SystemExit("use Python without -O")
    p = ArgumentParser()
    p.add_argument("--length", type=int, default=3)
    p.add_argument("--random", type=int, default=3000)
    p.add_argument("--sanitize", action="store_true")
    p.add_argument("--child", type=Path, help="internal")
    args = p.parse_args()
    if args.child:
        compare(args.child, args.length, args.random)
        return
    with tempfile.TemporaryDirectory() as work:
        for cc in ("gcc", "clang"):
            folder = Path(work) / cc
            host.build(folder, cc, args.sanitize)
            env = host.instrument(cc) if args.sanitize else None
            sp.run(
                [
                    sys.executable,
                    "-S",
                    __file__,
                    "--child",
                    folder,
                    "--length",
                    str(args.length),
                    "--random",
                    str(args.random),
                ],
                env=env,
                check=True,
            )
            print(cc, "ok", flush=True)


if __name__ == "__main__":
    main()
