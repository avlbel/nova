"""One checked scalar loop. No rewriting and no assumed input length."""

from collections import defaultdict
from dataclasses import dataclass

ALLOWED = frozenset(
    "param literal var let id unary binary assign return if while".split()
)


@dataclass(frozen=True)
class Bound:
    accumulator: int
    word: int
    divisor: int
    test: int
    upper64: int


def literal(op):
    if op.op == "literal" and op.type == "usize":
        return int(op.tag)


def reads(op, root):
    return op.op == "id" and op.type == "usize" and op.root == root


def shrinking(ir):
    """Map add id to a certificate. Work is linear in the graph size."""
    loops = []
    writes = defaultdict(list)
    for op in ir.ops:
        if op.op not in ALLOWED or op.type not in ("void", "usize", "bool"):
            return {}
        if op.op == "unary" and op.tag != "!":
            return {}
        if op.op == "while":
            loops.append(op)
        if op.op == "assign":
            value, target = ir.inputs(op)
            if target.op != "id" or op.root is None or op.writes != (op.root,):
                return {}
            writes[op.root].append((op, value))
    if len(loops) != 1 or loops[0].scope != 0:
        return {}
    loop = loops[0]
    (body,) = loop.regions
    # A direct statement is reached on every back edge. No other write
    # to this local is admitted anywhere, even outside the loop.
    words = {}
    for root, updates in writes.items():
        var = ir.ops[root]
        if len(updates) != 1 or var.op != "var" or var.scope != 0 or var.id >= loop.id:
            continue
        row, rhs = updates[0]
        if row.scope != body or rhs.op != "binary" or rhs.tag != "/":
            continue
        x, k = ir.inputs(rhs)
        d = literal(k)
        if d is not None and d >= 2 and reads(x, root):
            words[root] = d
    if not words:
        return {}
    digits = {}
    for key in ir.regions[body]:
        row = ir.ops[key]
        if row.op != "let" or row.type != "usize":
            continue
        (value,) = ir.inputs(row)
        if value.op == "binary" and value.tag == "%":
            x, k = ir.inputs(value)
            if x.root in words and reads(x, x.root) and literal(k):
                digits[row.id] = x.root

    # A guard need only exclude zero. The remainder and quotient need
    # not use the same constant. Sibling arms never share a new fact.
    def guard(test):
        if test.op != "binary" or test.tag not in ("==", "!=", ">", ">="):
            return None
        x, k = ir.inputs(test)
        if x.op != "id" or x.root not in digits:
            return None
        c = literal(k)
        if c is None:
            return None
        if test.tag == ">=" and c == 0:
            return None
        arm = int((test.tag == "==" and c == 0) or (test.tag == "!=" and c != 0))
        return arm, digits[x.root], test.id

    under = {}
    work = [(body, None)]
    while work:
        scope, active = work.pop()
        for key in ir.regions[scope]:
            row = ir.ops[key]
            if row.op == "if":
                g = guard(ir.inputs(row)[0])
                for i, branch in enumerate(row.regions):
                    work.append((branch, g[1:] if g and g[0] == i else active))
            if row.op == "assign" and active is not None:
                under[key] = active
    safe = {}
    for root, updates in writes.items():
        acc = ir.ops[root]
        if (
            acc.op != "var"
            or acc.type != "usize"
            or acc.scope != 0
            or acc.id >= loop.id
        ):
            continue
        init = literal(ir.inputs(acc)[0])
        if init is None:
            continue
        upper = init
        places = []
        for row, value in updates:
            if value.op != "binary" or value.tag not in ("+", "-"):
                break
            a, b = ir.inputs(value)
            if not reads(a, root) or literal(b) is None:
                break
            if value.tag == "-":
                # A checked subtraction either stops or cannot increase acc.
                continue
            if row.id not in under:
                break
            word, test = under[row.id]
            upper += 64 * literal(b)
            if upper >= 2**32:
                break
            if value.risks == ("overflow",):
                places.append((value.id, word, test))
        else:
            for site, word, test in places:
                safe[site] = Bound(root, word, words[word], test, upper)
    return safe
