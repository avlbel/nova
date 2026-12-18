"""Experimental single-loop proof. No dependence on a producer or fusion plan."""

from collections import Counter

from flow01 import plan, rows, tree
from ir01 import optimize
from lookup01 import literal_var
from propagate01 import Output


BODY = {"id", "field", "index", "literal", "binary", "method", "assign", "if", "let", "var"}


def unit(ir, write):
    if write.op != "assign":
        return None
    add, dest = ir.inputs(write)
    if dest.op != "id" or add.op != "binary" or add.tag != "+":
        return None
    var = ir.ops[dest.root]
    if var.op != "var" or var.type != "usize":
        return None
    a, b = ir.inputs(add)
    if a.op == "literal":
        a, b = b, a
    if a.op == "id" and a.root == var.id and b.op == "literal" and int(b.tag) == 1:
        return add


def max_writes(ir, region, root):
    # Concatenation adds, exclusive alternatives take a maximum. Called
    # only after ruling out loops, jumps and indirect scalar writes.
    total = 0
    for row in rows(ir, region):
        if row.op == "if":
            total += max(max_writes(ir, child, root) for child in row.regions)
        elif root in row.writes:
            total += 1
    return total


def classify(ir, loop, write, borrowed):
    if not loop or loop.op != "while":
        return "no_while"
    test, = ir.inputs(loop)
    if test.op != "binary" or test.tag not in ("<", ">"):
        return "guard"
    index, limit = ir.inputs(test)
    if test.tag == ">":
        index, limit = limit, index
    if index.op != "id" or index.type != "usize" or limit.type != "usize":
        return "guard"
    i, c = index.root, write.root
    if i == c:
        return "index"
    var = ir.ops[c]
    if var.scope != loop.scope or not literal_var(ir, var) or int(ir.inputs(var)[0].tag):
        return "start"
    if c in borrowed or i in borrowed:
        return "borrow"
    if ir.uses[c][0] < loop.id:
        return "prior_use"
    if write.scope == loop.regions[0]:
        return "unconditional"
    body = list(tree(ir, loop))
    for op in body:
        if op is loop:
            continue
        if op.op in ("while", "loop", "continue", "break", "return"):
            return "control"
        if op.op not in BODY or (op.op == "method" and op.tag != "byte"):
            return "effects"
        if "*" in op.writes:
            # An indexed array store cannot modify a non-address-taken scalar.
            if op.op != "assign" or ir.inputs(op)[1].op != "index":
                return "effects"
    step = rows(ir, loop.regions[0])[-1]
    if not unit(ir, step) or step.root != i:
        return "step"
    if any(i in v.writes and v is not step for v in body):
        return "index_write"
    if any(c in v.writes and not unit(ir, v) for v in body):
        return "other_write"
    if max_writes(ir, loop.regions[0], c) != 1:
        return "multiple"
    return "bound"


def decisions(ir):
    enclosing = {}
    borrowed = set()
    for v in ir.ops:
        if v.op == "unary" and v.tag.startswith("&"):
            borrowed.add(v.root)
        for region in v.regions:
            enclosing[region] = v if v.op in ("while", "loop") else enclosing.get(v.scope)
    for v in ir.ops:
        add = unit(ir, v)
        if add:
            reason = "ir" if not add.risks else classify(ir, enclosing.get(v.scope), v, borrowed)
            yield add, reason


def generate(src, *, stream=False):
    # Use the same typed nodes and check plans as the baseline. Do not select
    # a pair or mutate risk information before computing the independent proof.
    base, graphs = optimize(src)
    sites = []
    for name, ir in graphs.items():
        for add, reason in decisions(ir):
            if reason == "bound":
                base.plans[name].safe.add(ir.sites[add.id])
                sites.append((name, add.site))
    if stream:
        for ir in graphs.values():
            ir.pipeline = plan(ir)
    if not stream and not sites:
        return base.build(True), sites
    out = Output(src, compact=False)
    out.program, out.fns = base.program, base.fns
    out.records, out.entities = base.records, base.entities
    out.narrow, out.trace, out.plans = Counter(), {}, base.plans
    out.eliminate, out.lookup = True, graphs if stream else {}
    return out.build(True), sites
