"""Run the ordinary and both B3 compilers on identical inputs in fresh processes."""

from argparse import ArgumentParser
from itertools import chain
from pathlib import Path
import tempfile

import audit_cli as cli
import host
import linear
import program_check
import tree_host


def programs():
    for i, source in enumerate(
        (
            program_check.program(),
            'fn f(){let x = "\\u0000\\ud83d\\ude42"}',
            "fn f(){let x:Array<i32>=Array<i32>()}",
            "fn f(){ x? }\nfn f(bad",
            "fn f(x: int[2..0]) {}",
            'fn f() { let x = "\\uD800" }',
        )
    ):
        for mode in cli.COMMANDS:
            for diag in (0, 1):
                yield ("B3", i, -1), source.encode(), mode, diag


def main():
    if not __debug__:
        raise SystemExit("use Python without -O")
    p = ArgumentParser()
    p.add_argument("--mutate", action="store_true")
    p.add_argument("--index", type=int, default=0)
    p.add_argument("--shards", type=int, default=1)
    args = p.parse_args()
    assert 0 <= args.index < args.shards
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        runs = [host.build(root / "python", None)]
        for cc in ("gcc", "clang"):
            runs.append(tree_host.build(root / cc, cc))
        examples = (
            None if args.mutate else chain(programs(), cli.jobs(False), linear.quoted())
        )
        cli.audit(root, args.mutate, args.index, args.shards, 0, None, runs, examples)


if __name__ == "__main__":
    main()
