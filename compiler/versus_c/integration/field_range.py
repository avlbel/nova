"""Recognize successful prefix writes without changing unconditional IR facts."""

from dataclasses import dataclass

from flow01 import Keep, loop, require, rows
from intervals01 import FULL


@dataclass(frozen=True)
class FieldRange:
    # IDs in a single typed function. At 'read', if counter < limit.len,
    # this cell came from 'store'. No guarantee of reaching either operation.
    store: int
    read: int
    counter: int
    limit: int
    interval: tuple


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


def fill(ir, seq):
    require(ir.ops[seq.array].type == "&Array<usize>", "immutable extent")
    store = seq.body[-2]
    require(store.op == "assign", "store")
    record, place = ir.inputs(store)
    require(record.op == "record", "constructor")
    owner = element(ir, place, seq.counter)
    require(owner.type == f"&mut Array<{record.tag}>", "record array")
    names = set()

    def pure(v):
        require(v.type == "usize", "word")
        if v.op == "binary":
            for arg in ir.inputs(v):
                pure(arg)
        elif v.op == "index":
            src = element(ir, v, seq.counter)
            require(src.type == "&Array<usize>", "input")
        else:
            require(v.op == "literal" or v.op == "id" and v.root in names, "operand")

    # No skips, additional mutations, calls or escapes before the step.
    for stmt in seq.body[:-2]:
        require(stmt.op == "let", "binding")
        pure(ir.ops[stmt.inputs[0]])
        names.add(stmt.id)
    bounds = {}
    for key, arg in zip(record.fields, ir.inputs(record), strict=True):
        pure(arg)
        if arg.interval and arg.interval != FULL:
            bounds[key] = arg.interval
    require(bounds, "no narrower field")
    return owner.id, store.id, bounds


def reads(ir, seq, owner, bounds):
    require(seq.array == owner, "different array")
    matches = []

    def visit(v):
        require(v.type == "usize", "word")
        if v.op == "field":
            base = element(ir, ir.ops[v.inputs[0]], seq.counter)
            require(base.id == owner, "different owner")
            if v.tag in bounds:
                matches.append(v)
        elif v.op == "literal":
            return
        else:
            # Scalar calls may trap. Only their lack of writes matters here.
            require(v.op == "binary" or v.op == "call" and not v.writes, "effect")
            for arg in ir.inputs(v):
                visit(arg)

    for stmt in seq.body[:-1]:
        require(stmt.op == "assign", "other statement")
        value, place = ir.inputs(stmt)
        out = element(ir, place, seq.counter)
        require(out.type == "&mut Array<usize>", "other mutation")
        visit(value)
    return matches


def analyze(ir):
    """Stop each chain at the first unrecognized statement, including back edges."""
    result = []
    body = rows(ir, 0)
    for pos in range(len(body) - 3):
        try:
            first = counted(ir, body[pos], body[pos + 1])
            owner, store, bounds = fill(ir, first)
            for k in range(pos + 2, len(body) - 1, 2):
                use = counted(ir, body[k], body[k + 1])
                for read in reads(ir, use, owner, bounds):
                    result.append(
                        FieldRange(
                            store, read.id, use.counter, first.array, bounds[read.tag]
                        )
                    )
        except Keep:
            continue
    return result
