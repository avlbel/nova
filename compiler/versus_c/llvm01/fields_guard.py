"""Cross the single-parameter candidate with a separate guard-page oracle."""

from array import array
from itertools import product
from operator import gt, lt, ne
from pathlib import Path
from struct import pack, unpack
from tempfile import TemporaryDirectory

from varied_fault import levels, probe, site
from ir01 import checked_graphs
from isolate_probe import isolate, sc
from llvm_backend01 import adjacent as al
from versus_c.llvm01 import adjacent_fields as app, stage_cases

OPS = {"<": lt, ">": gt, "!=": ne}
FIELDS = ("id", "stock")
SOURCE = stage_cases.sources()["adjacent"]
ADAPTER = """
typedef S_Item Cell;
typedef Array_0_Item A;
extern size_t fn_work(A *);
size_t run_one(A *a, size_t op, size_t i, size_t j) {
    (void)op; (void)i; (void)j;
    return fn_work(a);
}
#define fn_work run_one
"""


def variants():
    for a, b, op in product(range(2), range(2), OPS):
        text = SOURCE.replace(
            "item.stock != items[read + 1].stock",
            f"item.{FIELDS[a]} {op} items[read + 1].{FIELDS[b]}",
        )
        yield a, b, op, text


def vectors(text, a, b, op, shift):
    trap = f"{site(text, 'items.truncate(write)')}: Nova trap: covered stack frame\n".encode()
    for x in app.boundaries():
        n = len(x)
        rows = [unpack("ii", pack("Q", v)) for v in x]
        kept = [v for v, p, q in zip(x, rows, rows[1:]) if OPS[op](p[a], q[b])]
        k = len(kept)
        out = array("Q", kept) + x[k:]
        for side in (0, 1):
            mark = 3
            start = probe.PAGE - 8 * n if side else 8 * mark
            if shift:
                start += -4 if side else 4
            page = bytearray(b"\xa5" * probe.PAGE)
            page[start : start + 8 * n] = out.tobytes()
            for mode in (0, 1, 2):
                packet = (
                    pack("8Q", 0, 0, 0, side, n, mark, mark + n, mode) + x.tobytes()
                )
                yield (
                    packet,
                    (trap if mode else None, k, mark + (n if mode else k), page),
                )


def exercise(tmp, text, a, b, op, build):
    code = probe.Compiler(text, compact=True).build(True)
    (tmp / "types.h").write_text(code[: code.index("\nsize_t fn_")] + ADAPTER)
    src, obj = tmp / "work.c", tmp / "work.o"
    src.write_text(code)
    for label, cc in build(src, obj, text):
        for shift in (False, True):
            inputs = list(vectors(text, a, b, op, shift))
            name = f"{a}{b}{op}-{label}-{int(shift)}"
            probe.exercise(tmp, name, cc, obj, inputs, False, shift)


def objects(p, src, obj, text):
    for cc in ("cc", "clang"):
        probe.build_c(cc, "-c", src, "-o", obj)
        yield cc, cc
    for mode in ("llvm", "solo"):
        ir = p.lower(text, mode)
        assert bool(p.selected) == (mode == "solo")
        if mode == "solo":
            assert ir == al.candidate(checked_graphs(text, library=True))
        probe.build.write_object(ir, obj)
        yield mode, "cc"


if __name__ == "__main__":
    if not __debug__:
        raise ValueError("keep assertions")
    sc.select(19)
    with TemporaryDirectory() as work, levels.profiles(isolate.profile()) as p:
        for a, b, op, text in variants():
            exercise(Path(work), text, a, b, op, lambda *args: objects(p, *args))
