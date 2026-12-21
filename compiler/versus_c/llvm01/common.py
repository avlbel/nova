"""One checked front end, PIC object per backend and identical LLD commands."""

import json
from pathlib import Path
import subprocess as sp
import sys
from time import perf_counter_ns

from build import link, write_object, target
from ir01 import optimize
from versus_c.llvm01.scalar import module


def compile_one(tool, source, output):
    target()
    obj = output.with_suffix(".o")
    start = perf_counter_ns()
    comp, graphs = optimize(source.read_text(), compact=True, library=False)
    front = perf_counter_ns()
    if tool == "llvm":
        write_object(module(graphs, False), obj)
    else:
        if tool not in ("gcc", "clang"):
            raise ValueError(tool)
        text = comp.build(False)
        sp.run(
            [tool, "-std=c11", "-O2", "-fPIC", "-x", "c", "-c", "-", "-o", obj],
            input=text.encode(),
            check=True,
        )
    ready = perf_counter_ns()
    link(obj, output)
    finish = perf_counter_ns()
    return dict(front=front - start, object=ready - front, link=finish - ready)


if __name__ == "__main__":
    tool, source, output = sys.argv[1:]
    print(json.dumps(compile_one(tool, Path(source), Path(output))))
