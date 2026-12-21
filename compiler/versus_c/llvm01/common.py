"""One checked front end, PIC object per backend and identical LLD commands."""

import json
from pathlib import Path
import subprocess as sp
import sys
from time import perf_counter_ns

from build import link, write_object, target
from ir01 import optimize
from versus_c.llvm01.scalar import module


def compile_one(tool, source, output, *, host=None, array_stack=False):
    target()
    obj = output.with_suffix(".o")
    start = perf_counter_ns()
    library = host is not None
    if library and array_stack:
        raise ValueError("array stack requires a standalone program")
    comp, graphs = optimize(source.read_text(), compact=True, library=library)
    front = perf_counter_ns()
    if tool == "llvm":
        if library:
            from versus_c.llvm01.borrow import emit

            ir = emit(graphs, True)
        elif array_stack:
            from versus_c.llvm01.owner import emit

            ir = emit(graphs)
        else:
            ir = module(graphs, False)
        write_object(ir, obj)
    else:
        if tool not in ("gcc", "clang"):
            raise ValueError(tool)
        text = comp.build(library)
        flags = [tool, "-std=c11", "-O2", "-fPIC"]
        if library:
            # Keep the translation unit name of the timed scan objects.
            unit = output.parent / "work.c"
            unit.write_text(text)
            sp.run([*flags, "-c", unit, "-o", obj], check=True)
        else:
            sp.run(
                [*flags, "-x", "c", "-c", "-", "-o", obj],
                input=text.encode(),
                check=True,
            )
    ready = perf_counter_ns()
    link(obj, output, *([host] if library else []))
    finish = perf_counter_ns()
    return dict(front=front - start, object=ready - front, link=finish - ready)


if __name__ == "__main__":
    stack = sys.argv[1:2] == ["--array-stack"]
    tool, source, output = sys.argv[2 if stack else 1 :]
    print(json.dumps(compile_one(tool, Path(source), Path(output), array_stack=stack)))
