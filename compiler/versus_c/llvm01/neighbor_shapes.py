"""Exercise every aligned field of every eligible layout on actual objects."""

import argparse
from pathlib import Path
import subprocess as sp
from tempfile import TemporaryDirectory

from short_cost import levels, sc
from versus_c.llvm01 import align_hint, loop_hint, neighbor, unroll
import word_shapes as ws


def program(types):
    predicates = " || ".join(
        f"(field=={k} && row.f{k} != a[i+1].f{k})" for k in range(len(types))
    )
    lines = ws.program(types).splitlines(keepends=True)
    (test,) = [i for i, line in enumerate(lines) if line.lstrip().startswith("if ")]
    lines[test] = f"        if i+1<a.len && ({predicates}) {{\n"
    return "".join(lines)


def check(tmp, version, p):
    count = total = 0
    for types in ws.shapes():
        text = program(types)
        src = tmp / "code.c"
        src.write_text(ws.Compiler(text, compact=True).build(True))

        def run(cc, path):
            nonlocal count, total
            dll = tmp / f"lib{count}.so"
            sp.run([cc, "-shared", "-fPIC", "-O2", path, "-o", dll], check=True)
            total += ws.checks(dll, types, adjacent=True)
            count += 1

        if version == 19:
            for cc in ("cc", "clang"):
                run(cc, src)
        for mode in p.MODES:
            ir = p.lower(text, mode)
            assert ("sub nuw i64" in ir) == (
                mode
                in ("trim", "joint", "current", "aligned", "loop64", *unroll.CANDIDATES)
            )
            obj = tmp / "code.o"
            sc.build.write_object(ir, obj)
            run("cc", obj)
    print(
        version, len(list(ws.shapes())), "layouts", count, "libraries", total, "calls"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", required=True, type=int, choices=(17, 19))
    parser.add_argument("--lib", type=Path)
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--current", action="store_true")
    choice.add_argument("--unroll", action="store_true")
    choice.add_argument("--aligned", action="store_true")
    choice.add_argument("--loop64", action="store_true")
    a = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    sc.select(a.version, a.lib)
    profile = neighbor.CurrentChecked if a.current else neighbor.Checked
    if a.aligned:
        profile = align_hint.Checked
    if a.loop64:
        profile = loop_hint.CostChecked
    with (
        TemporaryDirectory() as work,
        levels.profiles(unroll.Checked if a.unroll else profile) as p,
    ):
        check(Path(work), a.version, p)
