"""Observe state at a second destination, and after the loop's truncate."""

import argparse
import os
from pathlib import Path
from struct import pack
import tempfile

import external_check as probe
from ir01 import checked_graphs
from nova01 import Compiler
from resize_check import site
from versus_c.llvm01 import cursor


def versions():
    base = probe.module("Item")
    initial = pack("ii", 7, 1)
    changed = pack("ii", 42, 1)
    first = "items[write] = item"
    step = "write = write + 1"
    yield (
        "after-step",
        base.replace(first, "items[write] = Item { id:42, stock:1 }").replace(
            step, step + "\n            " + first
        ),
        initial,
        changed,
        1,
        first,
        True,
    )
    yield (
        "before-step",
        base.replace(step, step + "\n            " + step).replace(
            first, "items[write+1] = item"
        ),
        initial,
        initial,
        1,
        "items[write+1]",
        False,
    )
    negative = pack("ii", 8, -1)
    yield (
        "after-size",
        base.replace("return write", "items[0].stock=8\n    return write"),
        negative,
        negative,
        0,
        "items[0]",
        True,
    )
    yield (
        "length",
        base.replace("return write", "return items.len"),
        negative,
        negative,
        0,
        None,
        True,
    )
    yield (
        "inside",
        base.replace(first, "items.truncate(0)\n            " + first),
        initial,
        initial,
        0,
        first,
        False,
    )


def inputs(text, initial, changed, n, where):
    for side in range(2):
        raw = pack("8Q", 0, 0, 0, side, 1, 3, 4, 0) + initial
        page = bytearray(b"\xa5" * probe.PAGE)
        offset = probe.PAGE - 8 if side else 24
        page[offset : offset + 8] = changed
        error = None
        if where:
            error = f"{site(text, where)}: Nova trap: index out of range\n".encode()
        yield raw, (error, n, n + 3, page)


def verify(tmp, libs, controls):
    obj = tmp / "work.o"
    src = tmp / "work.c"
    for label, text, initial, changed, n, where, fast in versions():
        values = list(inputs(text, initial, changed, n, where))
        code = Compiler(text, compact=True).build(True)
        src.write_text(code)
        header = code[: code.index("size_t fn_compact(")]
        (tmp / "types.h").write_text(
            header + "typedef S_Item Cell;\ntypedef Array_0_Item A;\n"
        )
        for cc in ("cc", "clang"):
            probe.build_c(cc, "-c", src, "-o", obj)
            probe.exercise(tmp, label + "-" + cc, cc, obj, values, False)
        plan = cursor.plan(checked_graphs(text, library=True)["compact"])
        assert bool(plan) == fast, label
        if plan:
            assert len(plan.indices) == 1
        for mode in controls.MODES:
            ir = controls.lower(text, mode)
            for lib in libs:
                os.environ["NOVA_LLVM_LIB"] = lib
                probe.build.write_object(ir, obj)
                probe.exercise(
                    tmp,
                    label + "-" + mode + "-" + Path(lib).name,
                    "cc",
                    obj,
                    values,
                    False,
                )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--lib", action="append")
    parser.add_argument("--word", action="store_true")
    args = parser.parse_args()
    from versus_c.llvm01 import record_word

    if not __debug__:
        parser.error("keep assertions")
    with tempfile.TemporaryDirectory() as work:
        verify(
            Path(work),
            args.lib or [os.environ["NOVA_LLVM_LIB"]],
            record_word if args.word else cursor,
        )
