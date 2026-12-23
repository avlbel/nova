"""Report retained Python bodies, separating direct refusals and blocked callers."""

from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import tempfile

import arithmetic_host
import emit_check
import emit_host
import order_check
from call_parts import call_module
from compiler01 import Compiler
from order_ref import dependencies


def report(exe, name, source):
    compiler = Compiler(source)
    compiler.check_module(library=True)
    selected, definitions = call_module(
        source,
        exe,
        require_all=True,
        readers=True,
        stores=True,
        procedures=True,
        input_limit=emit_check.PUSH_INPUT,
    )
    mixed = emit_host.assemble(
        source, definitions, records=True, calls=selected, views=True
    )
    left = compiler.fns.keys() - selected.keys()
    print(name, len(source.encode()), sha256(source.encode()).hexdigest())
    print("bodies", len(selected), "of", len(compiler.fns))
    print(
        "baseline body bytes replaced",
        sum(len(compiler.done[k].encode()) for k in selected),
        "of",
        sum(len(b.encode()) for b in compiler.done.values()),
    )
    print(
        "definitions",
        len(definitions.encode()),
        sha256(definitions.encode()).hexdigest(),
    )
    print("unit", len(mixed.encode()), sha256(mixed.encode()).hexdigest())
    for k in sorted(left):
        waiting = sorted(set(dependencies(compiler.fns[k][3])) & left)
        print(k, "needs" if waiting else "direct", *waiting)
    for k in selected:
        assert set(dependencies(compiler.fns[k][3])).isdisjoint(left)


if __name__ == "__main__":
    opt = ArgumentParser()
    opt.add_argument("--cc", choices=["gcc", "clang"], default="gcc")
    args = opt.parse_args()
    with tempfile.TemporaryDirectory() as work:
        exe = Path(work) / "emit"
        arithmetic_host.build(exe, args.cc, push=True)
        report(exe, "order", order_check.program())
        report(exe, "emit", emit_check.program())
