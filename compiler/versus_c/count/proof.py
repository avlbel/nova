"""Isolated P1 experiment. Reuse #61's checked loop and dependency analysis."""

from collections import Counter

from propagate01 import Output
from flow01 import plan, rows, tree
from ir01 import optimize
from lookup01 import literal_var


def increments(ir):
    pair = ir.pipeline or plan(ir)
    if not pair:
        return
    first, second, p = pair
    if first.scope != 0 or p.filtered or p.reset:
        return
    # Require the exact extent, not just equality of two emitted C expressions.
    test, = ir.inputs(second)
    j = p.consumer[-1].root
    if test.less_than_len != (j, p.buffer.id):
        return
    # No aliases, opaque writes or extra iterations. flow01 already excludes
    # inner loops, early jumps and writes to j except the unconditional step.
    body = list(tree(ir, second))
    if any("*" in v.writes or v.op in ("unary", "call") for v in body):
        return
    for branch in p.consumer:
        if branch.op != "if":
            continue
        yes, no = (rows(ir, i) for i in branch.regions)
        if no or len(yes) != 1 or yes[0].op != "assign":
            continue
        write = yes[0]
        add, dest = ir.inputs(write)
        if dest.op != "id" or add.op != "binary" or add.tag != "+":
            continue
        counter = ir.ops[dest.root]
        if not (counter.scope == 0 and first.id < counter.id < second.id
                and literal_var(ir, counter) and int(ir.inputs(counter)[0].tag) == 0):
            continue
        value, one = ir.inputs(add)
        if not (value.op == "id" and value.root == counter.id
                and one.op == "literal" and int(one.tag) == 1):
            continue
        if any(counter.id in v.writes and v is not write for v in body):
            continue
        # The intervening statements are literal declarations. Both loops
        # visit each element once. Before this addition: counter <= j < len.
        if add.risks == ("overflow",):
            yield add


def generate(source, *, stream=True, prove=True):
    compiler, graphs = optimize(source, stream=stream)
    sites = []
    if prove:
        for name, ir in graphs.items():
            for add in increments(ir):
                compiler.plans[name].safe.add(ir.sites[add.id])
                sites.append((name, add.site))
    if sites:
        # Re-emit from the very same typed nodes. Output removes the check
        # before fuse copies the body to the fast path and the fallback.
        out = Output(source, compact=False)
        out.program, out.fns = compiler.program, compiler.fns
        out.records, out.entities = compiler.records, compiler.entities
        out.narrow, out.trace, out.plans = Counter(), {}, compiler.plans
        out.eliminate, out.lookup = True, compiler.lookup
        compiler = out
    return compiler.build(library=True), sites
