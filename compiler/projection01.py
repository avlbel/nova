"""Opt-in fusion of a complete prefix fill and projections of its fields.

The fast path may change write order, so its entire execution must be total.
The original checked IR body is always emitted for other lengths.
"""

from dataclasses import dataclass

from flow01 import Keep, loop, require, rows, tree
from intervals01 import FULL, arithmetic
from propagate01 import Output

MAX32 = 2**32 - 1


@dataclass(frozen=True)
class Value:
    c: str
    bounds: tuple


def formula(ir, v, leaf, width="size_t"):
    """Evaluate every intermediate in mathematical integers before lowering."""
    require(v.type == "usize", "non-word operand")
    if v.op == "literal":
        n = int(v.tag)
        require(0 <= n <= MAX32, "literal width")
        return Value(f"(({width})UINT32_C({n}))", (n, n))
    if v.op != "binary":
        return leaf(v)
    op = v.tag
    require(op in ("+", "-", "*", "/", "%"), "operation")
    a, b = [formula(ir, child, leaf, width) for child in ir.inputs(v)]
    require(op not in ("/", "%") or b.bounds[0] > 0, "possible zero divisor")
    lo, hi = arithmetic(op, a.bounds, b.bounds, ordered=False)
    # Word division/remainder cannot enlarge the dividend on either ABI.
    limit = FULL[1] if width == "size_t" and op in ("/", "%") else MAX32
    require(0 <= lo <= hi <= limit, "possible overflow")
    return Value(f"({a.c} {op} {b.c})", (lo, hi))


def counted(ir, start, node):
    require(node.op == "while" and start.op in ("var", "assign"), "loop")
    zero, *place = ir.inputs(start)
    require(zero.op == "literal" and zero.tag == "0", "reset")
    if place:
        require(place[0].op == "id", "direct reset")
    seq = loop(ir, node, reset=start)
    require(seq.array is not None and ir.ops[seq.array].op == "param", "extent")
    return seq


def element(ir, node, counter):
    require(node.op == "index", "element")
    base, index = ir.inputs(node)
    require(index.op == "id" and index.root == counter, "different index")
    require(base.op == "id" and ir.ops[base.root].op == "param", "direct base")
    return ir.ops[base.root]


def supply(ir, seq):
    """Only immutable inputs, straight-line word bindings and one record write."""
    store = seq.body[-2]
    require(store.op == "assign", "record write")
    record, place = ir.inputs(store)
    require(record.op == "record", "constructor")
    owner = element(ir, place, seq.counter)
    require(owner.type == f"&mut Array<{record.tag}>", "record array")
    require(
        all(t == "usize" for t in ir.f.comp.records[record.tag].values()),
        "field contract",
    )
    inputs, locals_, code = set(), {}, []

    def leaf(v):
        if v.op == "index":
            src = element(ir, v, seq.counter)
            require(src.type == "&Array<usize>", "mutable input")
            inputs.add(src.id)
            return Value(f"nova_a{src.id}[nova_i]", FULL)
        require(v.op == "id" and v.root in locals_, "unexpected binding")
        return locals_[v.root]

    for stmt in seq.body[:-2]:
        require(stmt.op == "let" and stmt.type == "usize", "other statement")
        value = formula(ir, ir.ops[stmt.inputs[0]], leaf)
        name = f"nova_t{stmt.id}"
        code.append(f"size_t {name} = {value.c};")
        locals_[stmt.id] = Value(name, value.bounds)
    fields, bounds = {}, {}
    for key, arg in zip(record.fields, ir.inputs(record), strict=True):
        value = formula(ir, arg, leaf)
        fields[key] = f".f_{key}={value.c}"
        # Intervals are conditional on this store. Never narrow a field type
        # or a public function's unrestricted argument in the original IR.
        if arg.interval:
            lo, hi = arg.interval
            if 0 <= lo <= value.bounds[0] <= value.bounds[1] <= hi <= MAX32:
                bounds[key] = arg.interval
    init = ", ".join(fields.values())
    code += [f"S_{record.tag} nova_row = {{{init}}};", "nova_rows[nova_i] = nova_row;"]
    pointer = f"S_{record.tag} *restrict nova_rows = v_{owner.tag}->data;"
    return owner, store, inputs, bounds, code, pointer


def projection(ir, rhs, field, graphs, value, width):
    """An expression over one field or a single-return unary word function."""
    graph, expr = ir, rhs
    if rhs.op == "call":
        require(rhs.inputs == (field.id,) and not rhs.writes, "call argument or effect")
        graph = graphs[rhs.tag]
        body = rows(graph, 0)
        require(
            list(graph.f.params.values()) == ["usize"]
            and graph.result == "usize"
            and len(body) == 1
            and body[0].op == "return",
            "callee body",
        )
        expr = graph.ops[body[0].inputs[0]]

    def leaf(v):
        if graph is ir:
            require(v.id == field.id, "other read or effect")
        else:
            require(v.op == "id" and v.root == 0, "other callee effect")
        return value

    return formula(graph, expr, leaf, width)


def plan(ir, graphs):
    body = rows(ir, 0)
    require(len(body) >= 5 and len(body) % 2 == 1, "shape")
    require(body[-1].op == "return" and ir.result == "usize", "return")
    first = counted(ir, *body[:2])
    source = ir.ops[first.array]
    require(source.type == "&Array<usize>", "immutable extent")
    owner, store, inputs, bounds, prefix, pointer = supply(ir, first)
    pointers = [pointer]
    outputs = {owner.id}
    suffix, sites = [], []
    for k in range(2, len(body) - 1, 2):
        seq = counted(ir, body[k], body[k + 1])
        require(seq.array == owner.id, "different extent")
        require(len(seq.body) == 2 and seq.body[0].op == "assign", "consumer")
        rhs, place = ir.inputs(seq.body[0])
        dest = element(ir, place, seq.counter)
        # Nova callers must already provide independent unique arguments.
        require(dest.type == "&mut Array<usize>" and dest.id not in outputs, "output")
        outputs.add(dest.id)
        name = f"nova_out{dest.id}"
        pointers.append(f"size_t *restrict {name} = v_{dest.tag}->data;")
        reads = [v for v in tree(ir, rhs) if v.op == "field"]
        require(len(reads) == 1, "need one field")
        read = reads[0]
        base = element(ir, ir.ops[read.inputs[0]], seq.counter)
        require(base.id == owner.id and read.tag in bounds, "unproved field")
        fresh = Value(f"((uint32_t)nova_row.f_{read.tag})", bounds[read.tag])
        hot = projection(ir, rhs, read, graphs, fresh, "uint32_t")
        prefix.append(f"{name}[nova_i] = (size_t)({hot.c});")
        sites.append(
            dict(
                site=read.site,
                field=read.tag,
                interval=fresh.bounds,
                counter=ir.ops[seq.counter].tag,
                output=dest.tag,
            )
        )
        if suffix is not None:
            old = Value(f"nova_rows[nova_i].f_{read.tag}", FULL)
            try:
                wide = projection(ir, rhs, read, graphs, old, "size_t")
            except Keep:
                # A potentially trapping old value would make projecting
                # later outputs early observable. Require full coverage.
                suffix = None
            else:
                suffix.append(f"{name}[nova_i] = {wide.c};")

    result = ir.ops[body[-1].inputs[0]]
    require(result.op == "id" and result.root == seq.counter, "return counter")
    op = "<=" if suffix is not None else "=="
    lengths = [(source.tag, op, owner.tag)]
    init = []
    for param in ir.ops:
        if param.op != "param":
            continue
        if param.id in (first.array, owner.id):
            init.append(f"const size_t nova_n{param.id} = v_{param.tag}->len;")
        elif param.id in outputs:
            lengths.append((param.tag, ">=", owner.tag))
        else:
            require(param.type == "&Array<usize>", "other parameter")
            lengths.append((param.tag, ">=", source.tag))
        if param.id in inputs:
            init.append(f"const size_t *nova_a{param.id} = v_{param.tag}->data;")

    m, n = f"nova_n{first.array}", f"nova_n{owner.id}"
    guard = " && ".join(f"v_{a}->len {cmp} v_{b}->len" for a, cmp, b in lengths)
    code = [f"if ({guard}) {{", *init, *pointers]
    code += [f"for (size_t nova_i=0; nova_i<{m}; ++nova_i) {{", *prefix, "}"]
    if suffix is not None:
        code += [f"for (size_t nova_i={m}; nova_i<{n}; ++nova_i) {{", *suffix, "}"]
    code += [f"return {n};", "}"]
    return code, dict(
        store=store.site,
        limit=source.tag,
        records=owner.tag,
        lengths=lengths,
        suffix=suffix is not None,
        reads=sites,
    )


class ProjectionOutput(Output):
    def checked_function(self, k, params, ret, body):
        f = super().checked_function(k, params, ret, body)
        if self._store_plan(k) is not None:
            return f
        trace = self.trace[k]
        try:
            code, info = plan(self.graphs[k], self.graphs)
        except Keep as reason:
            trace["projection"] = {"reason": str(reason)}
        else:
            f.lines[:0] = code
            trace.update(fused=True, projection=info)
        return f
