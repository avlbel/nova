"""Build the separate checked arithmetic compiler from Nova via Python."""

from argparse import ArgumentParser
import os
from pathlib import Path
import subprocess as sp
import tempfile

import emit_check
import verify as v

PREAMBLE = emit_check.PREAMBLE + (v.HERE / "arithmetic_runtime.h").read_text()


VIEW_PREAMBLE = PREAMBLE + (v.HERE / "views_runtime.h").read_text()


READER_PREAMBLE = (v.HERE.parent / "runtime01.h").read_text() + VIEW_PREAMBLE


def build(
    path,
    cc="gcc",
    sanitize=False,
    *,
    blocks=False,
    updates=False,
    loops=False,
    calls=False,
    views=False,
    readers=False,
    forward=False,
    stores=False,
    reborrow=False,
    procedures=False,
    push=False,
    places=False,
):
    mode = (
        6
        if views
        else 5
        if calls
        else 4
        if loops
        else 3
        if updates
        else 2
        if blocks
        else 1
    )
    if readers or forward:
        mode = 8 if forward else 7
    if stores:
        mode = 9
    if reborrow:
        mode = 10
    if procedures:
        mode = 11
    if push:
        mode = 12
    if places:
        mode = 13
    flags = v.FLAGS + ["-DEMIT_RECORDS=1", f"-DEMIT_MODE={mode}"]
    if sanitize:
        flags.extend([*v.SAN, "-no-pie"])
        if cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
            flags.extend(["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]])
    with tempfile.TemporaryDirectory() as work:
        source = emit_check.program()
        (Path(work) / "lexer.c").write_text(v.check(source))
        sp.run(
            [cc, *flags, "-I", work, v.HERE / "emit_driver.c", "-o", path],
            check=True,
            timeout=120,
        )


if __name__ == "__main__":
    opt = ArgumentParser()
    opt.add_argument("output", type=Path)
    opt.add_argument("--cc", choices=["gcc", "clang"], default="gcc")
    opt.add_argument("--sanitize", action="store_true")
    profile = opt.add_mutually_exclusive_group()
    profile.add_argument("--blocks", action="store_true")
    profile.add_argument("--updates", action="store_true")
    profile.add_argument("--loops", action="store_true")
    profile.add_argument("--calls", action="store_true")
    profile.add_argument("--views", action="store_true")
    profile.add_argument("--readers", action="store_true")
    profile.add_argument("--forward", action="store_true")
    profile.add_argument("--stores", action="store_true")
    profile.add_argument("--reborrow", action="store_true")
    profile.add_argument("--procedures", action="store_true")
    profile.add_argument("--push", action="store_true")
    profile.add_argument("--places", action="store_true")
    args = opt.parse_args()
    build(
        args.output,
        args.cc,
        args.sanitize,
        blocks=args.blocks,
        updates=args.updates,
        loops=args.loops,
        calls=args.calls,
        views=args.views,
        readers=args.readers,
        forward=args.forward,
        stores=args.stores,
        reborrow=args.reborrow,
        procedures=args.procedures,
        push=args.push,
        places=args.places,
    )
