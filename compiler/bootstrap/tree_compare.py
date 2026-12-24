"""Check B3 transfer of accepted trees, literal bytes and first errors."""

from argparse import ArgumentParser
from collections import Counter
from importlib.util import module_from_spec, spec_from_file_location
from itertools import chain
from pathlib import Path
import subprocess as sp
import sys
import tempfile

import host
import program_check as programs
import sparse_check
import tree_host
import verify as v


def result(cls, s):
    try:
        p = cls(s).parse()
    except v.Error as err:
        return err.code, err.pos, err.message, err.related
    return "ok", list(p.records.items()), p.entities, list(p.functions.items())


def quoted(count):
    from literals_check import fuzz

    for s in fuzz(count, 2357):
        yield "fn f() { let x = " + s + " }"


def installed_adapter(folder):
    # The reference helpers import the repository's materialize.py at startup.
    # Bind the adapter to its own sibling even when that name is already cached.
    def load(name):
        spec = spec_from_file_location(name, folder / (name + ".py"))
        mod = module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    previous = sys.modules.get("materialize")
    decoder = load("materialize")
    try:
        sys.modules["materialize"] = decoder
        mod = load("tree_adapter")
        assert mod.restore is decoder.restore and mod.canonical is decoder.canonical
        return mod
    finally:
        if previous is None:
            del sys.modules["materialize"]
        else:
            sys.modules["materialize"] = previous


def compare(folder, count):
    mod = installed_adapter(folder)
    sparse_check.check(mod, v.Parser, result)
    for source, error in (
        (None, TypeError),
        (b"abc", TypeError),
        ("\ud800", UnicodeError),
    ):
        try:
            mod.Parser(source).parse()
        except error:
            pass
        else:
            raise AssertionError((source, error))
    sample = 'fn f(a: String) { return "я\\u0000\\uD800\\uDC00" }'
    live = mod.Parser(sample).parse()
    control = v.Parser(sample).parse()
    assert live.functions == control.functions
    discarded = mod.Parser(sample).parse()
    discarded.functions.clear()
    assert mod.Parser(sample).parse().functions == control.functions
    stats = Counter()
    for s in chain(
        (s for _, s in v.corpus()),
        [programs.program(), sample],
        programs.examples(),
        programs.fuzz(count, 2351),
        quoted(count),
    ):
        expected = result(v.Parser, s)
        actual = result(mod.Parser, s)
        assert expected == actual, (s[:120], str(expected)[:180], str(actual)[:180])
        stats[expected[0]] += 1
    assert live.functions == control.functions
    # Materialization of nested blocks must not depend on Python's call stack.
    depth = 16384
    tree = mod.Parser(
        "fn f() {" + "loop {" * depth + "break" + "}" * (depth + 1)
    ).parse()
    body = tree.functions["f"][3]
    for _ in range(depth):
        (node,) = body
        assert node.op == "loop"
        body = node.args[1]
    assert len(body) == 1 and body[0].op == "break"
    print(sum(stats.values()), dict(stats), flush=True)


def main():
    if not __debug__:
        raise SystemExit("use Python without -O")
    p = ArgumentParser()
    p.add_argument("--random", type=int, default=2000)
    p.add_argument("--sanitize", action="store_true")
    p.add_argument("--child", type=Path)
    p.add_argument("--cc", choices=("gcc", "clang"))
    args = p.parse_args()
    if args.child:
        compare(args.child, args.random)
        return
    with tempfile.TemporaryDirectory() as work:
        for cc in (args.cc,) if args.cc else ("gcc", "clang"):
            folder = Path(work) / cc
            tree_host.build(folder, cc, args.sanitize)
            env = host.instrument(cc) if args.sanitize else None
            sp.run(
                [
                    sys.executable,
                    "-S",
                    __file__,
                    "--child",
                    folder,
                    "--random",
                    str(args.random),
                ],
                env=env,
                check=True,
            )
            print(cc, "ok", flush=True)


if __name__ == "__main__":
    main()
