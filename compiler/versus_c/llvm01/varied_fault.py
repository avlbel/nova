"""Cross the frame failure with two index errors after selection."""

import argparse
from pathlib import Path
from struct import pack
import tempfile

import external_check as probe
from resize_check import site
from short_time import levels, short, lt
from versus_c.llvm01 import varied_cases as vc


def scenario(kind):
    return (
        vc.source(kind, "route")
        .replace("Array<Item>)", "Array<Item>, op:usize, i:usize, j:usize)")
        .replace("return write", "if op==1 { items[i] = items[j] }\n    return write")
    )


def vectors(kind, text, shift):
    for x in vc.boundaries(kind):
        y = vc.model(kind, x)
        n, k = len(x), y[0]
        for side in (0, 1):
            mark, cap = 3, 3 + n
            start = probe.PAGE - 8 * n if side else 8 * mark
            if shift:
                start += -4 if side else 4
            page = bytearray(b"\xa5" * probe.PAGE)
            page[start : start + 8 * n] = y[1:].tobytes()
            for mode in (0, 1, 2):
                for op, j in ((0, 0), (1, n + 1), (1, 0)):
                    raw = pack("8Q", op, k, j, side, n, mark, cap, mode) + x.tobytes()
                    error = None
                    if mode:
                        why = "covered stack frame"
                        where = "items.truncate(write)"
                    elif op:
                        why = "index out of range"
                        where = "items[j]" if j >= k else "items[i]"
                    if mode or op:
                        error = f"{site(text, where)}: Nova trap: {why}\n".encode()
                    yield raw, (error, k, mark + (n if mode else k), page)


def verify(tmp, kind, version, p):
    ir = exercise(tmp, kind, version, p, scenario(kind), ("llvm", "word", "route"))
    assert ir["llvm"] != ir["word"] == ir["route"]


def exercise(tmp, kind, version, p, text, modes, cases=vectors):
    code = probe.Compiler(text, compact=True).build(True)
    src = tmp / "work.c"
    src.write_text(code)
    obj = tmp / "work.o"
    # Copy types only. Including functions preceding work defines them twice.
    prefix = code[: code.index("\nsize_t fn_") + 1]
    (tmp / "types.h").write_text(
        prefix + "typedef S_Item Cell;\ntypedef Array_0_Item A;\n"
    )

    def check(mode, cc):
        for shift in (False, True):
            inputs = list(cases(kind, text, shift))
            probe.exercise(
                tmp,
                f"{kind}-{mode}-{version}-{int(shift)}",
                cc,
                obj,
                inputs,
                False,
                shift,
            )

    if version == 19:
        for cc in ("cc", "clang"):
            probe.build_c(cc, "-c", src, "-o", obj)
            check(cc, cc)
    ir = {}
    for mode in modes:
        ir[mode] = p.lower(text, mode)
        probe.build.write_object(ir[mode], obj)
        check(mode, "cc")
    return ir


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", required=True, type=int, choices=(17, 19))
    parser.add_argument("--lib", type=Path)
    a = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    lt.lc.sc.select(a.version, a.lib)
    with tempfile.TemporaryDirectory() as work, levels.profiles(short.Checked) as p:
        for kind in vc.KINDS:
            verify(Path(work), kind, a.version, p)
