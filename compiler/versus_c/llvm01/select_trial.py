"""Harness-only compiler variant. Keep the same frontend and normal local analysis."""

from collections import Counter
import journal_build  # noqa: F401
import ir01
from select_records import SelectionOutput


def generate(text, variant=None, *, backend=SelectionOutput):
    front = ir01.Frontend(text, compact=False)
    front.typed, front.functions = {}, {}
    front.build(library=True)
    final = backend(text, compact=True, _parsed=front.program)
    final.variant = variant
    final.narrow, final.trace, final.plans = Counter(), {}, {}
    final.eliminate, final.lookup, final.graphs = True, {}, {}
    for name, graph, plan in ir01._graphs(front, 128):
        final.graphs[name] = graph
        final.plans[name] = plan
        if final._store_plan(name) is None:
            ir01._analyze_local(graph, plan, True, True)
    code = final.build(library=True)
    return code, final.trace
