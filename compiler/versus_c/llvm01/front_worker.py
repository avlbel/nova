"""Private benchmark process. Read only the supplied text and trusted compiler."""

from dataclasses import astuple
import gc
from hashlib import sha256
import json
from pathlib import Path
import sys
from time import perf_counter_ns
import tracemalloc


def measure(text, build, memory):
    gc.collect()
    gc.disable()
    try:
        if memory:
            tracemalloc.start()
        start = perf_counter_ns()
        graphs = build(text)
        ns = perf_counter_ns() - start
        peak = tracemalloc.get_traced_memory()[1] if memory else 0
    finally:
        if memory:
            tracemalloc.stop()
        gc.enable()
    fields = [
        (k, g.result, [astuple(op) for op in g.ops], g.regions, g.lifetimes)
        for k, g in graphs.items()
    ]
    content = json.dumps(fields, sort_keys=True).encode()
    return dict(
        ns=ns,
        peak=peak,
        functions=len(graphs),
        ops=sum(len(g.ops) for g in graphs.values()),
        ir=sha256(content).hexdigest(),
    )


if __name__ == "__main__":
    root = Path(sys.argv[1]).resolve()
    sys.path.insert(0, str(root))
    import ir01

    assert Path(ir01.__file__).resolve().parent == root
    if sys.argv[2] == "old":

        def build(text):
            return ir01.optimize(text, compact=True, library=False)[1]
    else:
        assert sys.argv[2] == "llvm"
        build = ir01.checked_graphs
    for n, line in enumerate(sys.stdin):
        seq, text, memory = json.loads(line)
        assert n == seq
        print(json.dumps(dict(seq=seq, **measure(text, build, memory))), flush=True)
