"""Cross condition and frame errors with selected functions and their callers."""

import argparse
from pathlib import Path
import subprocess as sp
from tempfile import TemporaryDirectory

from isolate_probe import PEER, isolate, levels, sc
from neighbor_fault import exercise, failing, scenario, vectors
from neighbor_shapes import program, ws


def shapes(tmp, version, p):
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
            assert bool(p.selected) == (mode != "llvm" and version == 19)
            obj = tmp / "code.o"
            sc.build.write_object(ir, obj)
            run("cc", obj)
    print("shapes", version, count, total, flush=True)


def faults(tmp, version, p):
    original = scenario("adjacent")
    peer = PEER.replace("items", "others")  # keep diagnostic sites unique
    prefixed = original.replace("fn work(", peer + "fn work(")
    live = original.replace(
        "items.truncate(write)",
        "if read != items.len { return 100 }\n    items.truncate(write)",
    )
    via = (
        original.replace("fn work(", "fn inside(")
        + """
fn work(a:&mut Array<Item>,op:usize,i:usize,j:usize)->usize {
    return inside(&mut a, op, i, j)
}
"""
    )
    for kind, text, is_fault, selected in (
        ("simple", original, False, True),
        ("live", live, False, False),
        ("inside", via, False, False),
        ("before", prefixed, False, True),
        ("after", original + peer, False, True),
        ("fault", original, True, True),
        ("multi", prefixed, True, True),
    ):
        if is_fault:
            text = text.replace("items[read + 1]", "items[read + 2]")
        cases = (
            failing if is_fault else lambda _, t, shift: vectors("adjacent", t, shift)
        )
        results = exercise(tmp, kind, version, p, text, p.MODES, cases)
        for mode in p.MODES:
            hit = (
                version == 19
                and selected
                and (mode == "local" or mode == "solo" and text.count("fn ") == 1)
            )
            assert (results[mode] != results["llvm"]) == hit
            assert ("llvm.loop.align" in results[mode]) == hit


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True, type=int, choices=(17, 19))
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    sc.select(args.version)
    with TemporaryDirectory() as work, levels.profiles(isolate.profile()) as p:
        shapes(Path(work), args.version, p)
        faults(Path(work), args.version, p)
