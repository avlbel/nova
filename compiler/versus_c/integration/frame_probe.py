"""Isolated frame experiments on a stream pair. No production imports."""

from collections import Counter

from ir01 import optimize
from lookup01 import literal_var
from propagate01 import Output, ARRAY


def candidate(ir, plan):
    if not ir.pipeline or not plan.array:
        return False
    first, second, p = ir.pipeline
    if first.scope or p.filtered or p.reset or p.guards:
        return False
    if p.buffer.type != ARRAY or plan.array != [p.buffer.id]:
        return False
    if ir.result not in ("usize", "bool", "i32"):
        return False
    if any(v.op in ("unary", "call") for v in ir.ops):
        return False
    if any(k != p.buffer.id and facts["owner"] for k, facts in ir.lifetimes.items()):
        return False
    (test,) = ir.inputs(second)
    if test.less_than_len != (p.consumer[-1].root, p.buffer.id):
        return False
    root = ir.regions[0]
    return (
        root[0] == p.buffer.id
        and root[-2] == second.id
        and ir.ops[root[-1]].op == "return"
        and all(literal_var(ir, ir.ops[i]) for i in root[1 : root.index(first.id)])
    )


def change(ir, f, mode, fallback=None):
    first, second, p = ir.pipeline
    if f.placement != [dict(site=p.buffer.site, type=ARRAY, above=None)]:
        return False

    def span(v):
        return f.statement_lines[ir.sites[v.id]]

    # Original statement spans and lengths of the two preserved fallback
    # bodies locate the fast arm. Assert the boundaries of this experiment.
    left, right = span(p.buffer)
    start, end = span(first)
    other, stop = span(second)
    a, b = span(ir.ops[ir.regions[0][-1]])
    assert stop == a
    cond = start + other - end
    last = len(f.lines) - (b - a) - 1
    split = last - (end - start) - (stop - other) - 1
    body = f.lines
    name = "v_" + p.buffer.tag
    assert (
        body[cond]
        == f"if ({p.extent} <= {name}.frame.stack->capacity - {name}.frame.mark) {{"
    )
    assert body[split] == "} else {" and body[last] == "}"
    assert body[-2] == f"leave_frame(&{name}.frame);"
    typ = f.ct(ARRAY)
    if mode == "probe":
        prep = [
            "size_t nova_next=0;",
            f'NStack *nova_lane=root_{typ}(&nova_next,"{p.buffer.site}");',
        ]
        guard = f"{p.extent} <= nova_lane->capacity - nova_lane->top"
        opening = [f'{typ} {name}=open_{typ}(nova_lane,"{p.buffer.site}");']
    else:
        assert mode in ("ready", "split")
        prep = [f"NStack *nova_lane=&lanes_{typ}[0];"]
        guard = (
            f"!nova_lane->depth && nova_lane->data && !nova_lane->top && "
            f"{p.extent} <= nova_lane->capacity"
        )
        if mode == "split":
            assert fallback
            f.lines = (
                body[:left]
                + prep
                + [f"if (!({guard})) return {fallback};"]
                + body[right:cond]
                + body[cond + 1 : split]
                + body[last + 1 : -2]
                + [body[-1]]
            )
            return True
        opening = body[left:right]
    f.lines = (
        body[:left]
        + prep
        + body[right:cond]
        + [f"if ({guard}) {{"]
        + body[cond + 1 : split + 1]
        + opening
        + body[split + 1 : last]
        + [body[-2]]
        + body[last:-2]
        + [body[-1]]
    )
    return True


class Probe(Output):
    def checked_function(self, k, params, ret, body):
        f = super().checked_function(k, params, ret, body)
        graph = self.lookup.get(k)
        if self.trace[k]["fused"] and candidate(graph, self.plans[k]):
            if change(graph, f, self.mode):
                self.applied.append(k)
        return f


def lower(source, mode, *, pack=True, library=True):
    assert mode in ("probe", "ready")
    c, _ = optimize(
        source,
        prove_count=True,
        prove_sum=True,
        stream=True,
        pack=pack,
        compact=True,
        library=library,
    )
    out = Probe(source, compact=True, _parsed=c.program)
    out.plans, out.lookup, out.narrow = c.plans, c.lookup, Counter()
    out.eliminate = True
    out.mode, out.applied, out.trace = mode, [], {}
    return out.build(library), out.applied
