"""Isolated re-emission of a total, checked prefix with ordinary IR fallback."""

from dataclasses import dataclass

from flow01 import Keep, require, rows, tree
from intervals01 import FULL, arithmetic
from ir01 import optimize
from versus_c.integration.field_range import analyze, counted, element, fill

MAX32 = 2**32 - 1


@dataclass(frozen=True)
class Value:
    c: str
    bounds: tuple


def formula(ir, v, leaf, width="size_t"):
    """Bound mathematical intermediates before emitting unsigned C operations."""
    require(v.type == "usize", "non-word")
    if v.op == "literal":
        n = int(v.tag)
        require(0 <= n <= MAX32, "literal width")
        return Value(f"(({width})UINT32_C({n}))", (n, n))
    if v.op != "binary":
        return leaf(v)
    op = v.tag
    require(op in ("+", "-", "*", "/", "%"), "operation")
    a, b = [formula(ir, child, leaf, width) for child in ir.inputs(v)]
    require(op not in ("/", "%") or b.bounds[0] > 0, "zero divisor")
    lo, hi = arithmetic(op, a.bounds, b.bounds, ordered=False)
    # Word division/remainder cannot enlarge the dividend. For +, -, *
    # prove a bound valid on both 32- and 64-bit targets before reordering.
    limit = FULL[1] if width == "size_t" and op in ("/", "%") else MAX32
    require(0 <= lo <= hi <= limit, "overflow")
    return Value(f"({a.c} {op} {b.c})", (lo, hi))


def supply(ir, seq, record):
    locals_ = {}
    code = []

    def leaf(v):
        if v.op == "index":
            src = element(ir, v, seq.counter)
            return Value(f"v_{src.tag}->data[nova_i]", FULL)
        require(v.op == "id" and v.root in locals_, "unexpected binding")
        return locals_[v.root]

    for stmt in seq.body[:-2]:
        require(stmt.type == "usize", "local contract")
        value = formula(ir, ir.ops[stmt.inputs[0]], leaf)
        name = f"nova_t{stmt.id}"
        code.append(f"size_t {name} = {value.c};")
        locals_[stmt.id] = Value(name, value.bounds)
    fields = {}
    for key, arg in zip(record.fields, ir.inputs(record), strict=True):
        fields[key] = formula(ir, arg, leaf)
    init = ", ".join(f".f_{key}={v.c}" for key, v in fields.items())
    code.append(f"S_{record.tag} nova_row = {{{init}}};")
    code.append("nova_rows[nova_i] = nova_row;")
    return code, fields


def projection(ir, rhs, field, graphs, value, width):
    graph, expr = ir, rhs
    if rhs.op == "call":
        require(rhs.inputs == (field.id,), "argument")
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
            require(v.id == field.id, "other read")
        else:
            require(v.op == "id" and v.root == 0, "other effect")
        return value

    return formula(graph, expr, leaf, width)


def plan(ir, graphs):
    body = rows(ir, 0)
    require(len(body) >= 5 and len(body) % 2 == 1, "shape")
    require(body[-1].op == "return" and ir.result == "usize", "return")
    facts = {f.read: f for f in analyze(ir)}
    require(facts, "missing prefix")
    first = counted(ir, *body[:2])
    owner, store, _ = fill(ir, first)
    record, _ = ir.inputs(ir.ops[store])
    require(
        all(t == "usize" for t in ir.f.comp.records[record.tag].values()),
        "field contract",
    )
    prefix, fields = supply(ir, first, record)
    records = ir.ops[owner].tag
    src = ir.ops[first.array].tag
    n, m = f"v_{records}->len", f"v_{src}->len"
    pointers = [f"S_{record.tag} *restrict nova_rows = v_{records}->data;"]
    outputs = {owner}
    suffix = []
    sites = []

    for k in range(2, len(body) - 1, 2):
        seq = counted(ir, body[k], body[k + 1])
        require(len(seq.body) == 2 and seq.body[0].op == "assign", "consumer")
        rhs, place = ir.inputs(seq.body[0])
        dest = element(ir, place, seq.counter)
        require(dest.id not in outputs, "overlapping output")
        outputs.add(dest.id)
        name = f"nova_out{dest.id}"
        pointers.append(f"size_t *restrict {name} = v_{dest.tag}->data;")
        reads = [v for v in tree(ir, rhs) if v.op == "field"]
        require(len(reads) == 1 and reads[0].id in facts, "need one field")
        read = reads[0]
        fact = facts[read.id]
        require(
            fact.store == store and fact.counter == seq.counter, "different producer"
        )
        low, high = fact.interval
        actual = fields[read.tag].bounds
        require(0 <= low <= actual[0] <= actual[1] <= high <= MAX32, "field width")
        fresh = Value(f"((uint32_t)nova_row.f_{read.tag})", fact.interval)
        hot = projection(ir, rhs, read, graphs, fresh, "uint32_t")
        prefix.append(f"{name}[nova_i] = (size_t)({hot.c});")
        sites.append(dict(site=read.site, field=read.tag, interval=fact.interval))
        if suffix is not None:
            old = Value(f"nova_rows[nova_i].f_{read.tag}", FULL)
            try:
                wide = projection(ir, rhs, read, graphs, old, "size_t")
            except Keep:
                # Any possible trap in the tail requires a full update.
                suffix = None
            else:
                suffix.append(f"{name}[nova_i] = {wide.c};")

    result = ir.ops[body[-1].inputs[0]]
    require(result.op == "id" and result.root == seq.counter, "return counter")
    op = "<=" if suffix is not None else "=="
    tests = [f"{m} {op} {n}"]
    for param in ir.ops:
        if param.op != "param" or param.id in (first.array, owner):
            continue
        if param.id in outputs:
            tests.append(f"v_{param.tag}->len >= {n}")
        else:
            require(param.type == "&Array<usize>", "other parameter")
            tests.append(f"v_{param.tag}->len >= {m}")

    code = ["if (" + " && ".join(tests) + ") {", *pointers]
    code += [f"for (size_t nova_i=0; nova_i<{m}; ++nova_i) {{", *prefix, "}"]
    if suffix is not None:
        code += [f"for (size_t nova_i={m}; nova_i<{n}; ++nova_i) {{", *suffix, "}"]
    code += [f"return {n};", "}"]
    return code, dict(
        store=ir.ops[store].site,
        limit=src,
        records=records,
        suffix=suffix is not None,
        reads=sites,
    )


def generate(text):
    comp, graphs = optimize(text, compact=True)
    plans = {}
    for key, graph in graphs.items():
        if comp.trace[key].get("deferred"):
            continue
        try:
            code, plans[key] = plan(graph, graphs)
        except Keep:
            continue
        header, normal = comp.done[key].split("\n", 1)
        assert header.endswith(" {")
        comp.done[key] = "\n".join([header, *code, normal])
    return comp, plans
