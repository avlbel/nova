"""Isolated variants. The normal compiler does not import this module."""

from collections import Counter

from flow01 import plan as choose, tree
from ir01 import optimize
from lookup01 import fuse, literal_var
from nova01 import ctype
from propagate01 import ARRAY, Local, Output


def complete(ir, pair, storage):
    if not pair:
        return False
    first, second, p = pair
    (test,) = ir.inputs(second)
    return (
        first.scope == 0
        and not p.filtered
        and not p.reset
        and p.buffer.type == ARRAY
        and p.buffer.id in (storage.array or ())
        and test.less_than_len == (p.consumer[-1].root, p.buffer.id)
    )


def reductions(ir, pair, storage):
    if not complete(ir, pair, storage):
        return
    first, second, p = pair
    upper = storage.elements[1]
    if not 1 < upper < 2**64 - 1:
        return
    writes = Counter()
    for op in tree(ir, second):
        if op.op in ("unary", "call"):
            return
        if "*" in op.writes:
            # flow01 has already validated this direct output. An array
            # parameter cannot refer to a scalar created between the loops.
            if op.op != "assign":
                return
            _, dst = ir.inputs(op)
            if dst.op != "index" or dst.root is None:
                return
            root = ir.ops[dst.root]
            if root.op != "param" or root.type != "&mut Array<usize>":
                return
        writes.update(op.writes)
    reads = {r.id for r in p.reads}
    for stmt in p.consumer:
        if stmt.op != "assign":
            continue
        add, dest = ir.inputs(stmt)
        if dest.op != "id" or add.op != "binary" or add.tag != "+":
            continue
        total = ir.ops[dest.root]
        if not (
            first.id < total.id < second.id
            and total.scope == 0
            and literal_var(ir, total)
            and int(ir.inputs(total)[0].tag) == 0
            and writes[total.id] == 1
        ):
            continue
        value, element = ir.inputs(add)
        if value.id in reads:
            value, element = element, value
        if (
            value.op == "id"
            and value.root == total.id
            and element.id in reads
            and add.risks == ("overflow",)
        ):
            # At iteration j the sum is <= j * upper. Check the target's
            # logical (unpacked) capacity before relying on this invariant.
            yield add, upper


def input_view(ir, first, fast):
    (test,) = ir.inputs(first)
    if not test.less_than_len:
        return fast
    src = ir.ops[test.less_than_len[1]]
    if src.op != "param" or src.type != "&Array<usize>":
        return fast
    name = "v_" + src.tag
    # The input descriptor is read-only. No copy of the input elements,
    # no pointer read for an empty descriptor and no uninitialized frame.
    return [
        f"{ctype(ARRAY)} nova_input={{.len={name}->len,.data={name}->len?{name}->data:NULL}};",
        "{",
        f"{ctype(ARRAY)} *{name}=&nova_input;",
        *fast,
        "}",
    ]


def reserve_once(ir, pair, storage, f, snapshot):
    if not complete(ir, pair, storage):
        return False
    first, second, p = pair
    if p.guards or any(x.op in ("call", "unary") for x in tree(ir, first)):
        return False
    start, stop = f.statement_lines[ir.sites[first.id]]
    pushes = [i for i in f.push_sites if start <= i < stop]
    if len(pushes) != 1:
        return False
    (i,) = pushes
    owner = "v_" + p.buffer.tag
    frame = owner + ".frame"
    # Preserve the old loop on capacity or frame mismatch. No operation
    # inside the producer can inspect the frame while it is being filled.
    guard = (
        f"{owner}.len==0 && {frame}.level=={frame}.stack->depth && "
        f"{p.extent}<={frame}.stack->capacity-{frame}.mark"
    )
    lines = f.lines
    fast = lines[start:i] + lines[i + 1 : stop]
    if snapshot:
        fast = input_view(ir, first, fast)
    lines[start:stop] = (
        [f"if ({guard}) {{", f'resize_frame({frame},{p.extent},"{p.action.site}");']
        + fast
        + ["} else {"]
        + lines[start:stop]
        + ["}"]
    )
    return True


class Probe(Output):
    def checked_function(self, k, params, ret, body):
        graph, pair, bounds = self.tasks[k]
        plan = self.plans[k]
        f = Local(self, k, params, ret, plan.width)
        f.block(body, set())
        seen = set()
        for i, site in f.arithmetic_sites.items():
            if site in plan.safe:
                f.lines[i] = ""
            elif site in bounds:
                u = bounds[site]
                f.lines[i] = (
                    f"if (NOVA_LIMIT(size_t) > SIZE_MAX / UINT64_C({u})) " + f.lines[i]
                )
                seen.add(site)
        assert seen == bounds.keys()
        for i, site in f.index_sites.items():
            if site in plan.indices:
                f.lines[i] = f.fast[i]
        if k in self.lookup:
            fuse(graph, f)
        elif self.reserve and reserve_once(graph, pair, plan, f, self.snapshot):
            self.reserved.append(k)
        return f


def lower(
    source,
    *,
    bounded=True,
    reserve=False,
    stream=False,
    pack=True,
    count=True,
    snapshot=False,
):
    if snapshot and not reserve:
        raise ValueError("snapshot requires reservation")
    if stream and reserve:
        raise ValueError("two alternative producer paths")
    c, graphs = optimize(
        source, prove_count=count, stream=stream, pack=pack, compact=True
    )
    out = Probe(source, compact=True, _parsed=c.program)
    out.plans, out.lookup, out.narrow = c.plans, c.lookup, Counter()
    out.snapshot = snapshot
    out.tasks, out.reserve, out.reserved = {}, reserve, []
    sites = []
    for name, g in graphs.items():
        pair = None if "deferred" in c.trace[name] else (g.pipeline or choose(g))
        bounds = {}
        if bounded:
            for add, upper in reductions(g, pair, c.plans[name]):
                bounds[g.sites[add.id]] = upper
                sites.append((name, add.site, upper))
        out.tasks[name] = g, pair, bounds
    return out.build(True), sites, out.reserved
