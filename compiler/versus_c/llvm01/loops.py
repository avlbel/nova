"""Two independent controls for checked scalar loops, Linux x86-64 only."""

from collections import defaultdict
from functools import partial

from ir01 import optimize
from versus_c.llvm01.scalar import Function, module

TOP = 2**64 - 1
CHOICES = ("llvm", "sum", "multiple", "both")


def literal(v):
    return int(v.tag) if v.op == "literal" and v.type == "usize" else None


def read(v, binding):
    return v.op == "id" and v.root == binding and v.type == "usize"


def binary(v, op):
    return v.op == "binary" and v.tag == op


def initial(ir, root, loop):
    var = ir.ops[root]
    if var.op == "var" and var.type == "usize" and var.scope == 0 and var.id < loop.id:
        return literal(ir.inputs(var)[0])


def body_rows(ir, scope):
    for key in ir.regions[scope]:
        v = ir.ops[key]
        yield v
        for child in v.regions:
            yield from body_rows(ir, child)


def sums(ir):
    """Return {add id: maximum result}. Scalar bindings cannot alias."""
    result = {}
    writes = defaultdict(list)
    for v in ir.ops:
        if v.op == "call":
            return result
        if v.op == "assign":
            writes[v.root].append(v.id)

    for key in ir.regions[0]:
        loop = ir.ops[key]
        if loop.op != "while":
            continue
        (test,) = ir.inputs(loop)
        if not binary(test, "<"):
            continue
        i, n = ir.inputs(test)
        if i.op != "id" or i.type != "usize" or initial(ir, i.root, loop) != 0:
            continue
        if literal(n) is not None:
            limit = literal(n)
        elif n.op == "id" and ir.ops[n.root].op == "let" and n.type == "usize":
            bound = ir.inputs(ir.ops[n.root])[0]
            if not binary(bound, "%"):
                continue
            d = literal(ir.inputs(bound)[1])
            if not d:
                continue
            # This value is used only if the immutable initializer succeeded.
            limit = d - 1
        else:
            continue

        (scope,) = loop.regions
        rows = list(body_rows(ir, scope))
        if not rows or any(row.op in ("loop", "while") for row in rows):
            continue
        step = rows[0]
        if step.op != "assign" or step.root != i.root or writes[i.root] != [step.id]:
            continue
        add = ir.inputs(step)[0]
        if not binary(add, "+"):
            continue
        left, right = ir.inputs(add)
        if not read(left, i.root) or literal(right) != 1:
            continue

        # No back edge within the body. The first statement increments i,
        # so each later update can add only a subset of 1..limit.
        for row in rows[1:]:
            if row.op != "assign" or writes[row.root] != [row.id]:
                continue
            base = initial(ir, row.root, loop)
            if base is None or row.root == i.root:
                continue
            add = ir.inputs(row)[0]
            if not binary(add, "+"):
                continue
            left, right = ir.inputs(add)
            if not read(left, row.root) or not read(right, i.root):
                continue
            high = base + limit * (limit + 1) // 2
            if high <= TOP:
                result[add.id] = high
    return result


def coefficients(d, width=64):
    """Only quotients q <= MAX/d can give the exact product d*q."""
    modulus = 1 << width
    if not (1 < d < modulus and d % 2):
        return None
    return pow(d, -1, modulus), (modulus - 1) // d


def multiple(ir, v):
    if v.op != "binary" or v.tag not in ("==", "!="):
        return None
    lhs, rhs = ir.inputs(v)
    if not binary(lhs, "%") or lhs.type != "usize" or literal(rhs) != 0:
        return None
    dividend, divisor = ir.inputs(lhs)
    d = literal(divisor)
    if d is None or (parts := coefficients(d)) is None:
        return None
    return dividend, parts


class Control(Function):
    def __init__(self, *args, choice):
        super().__init__(*args)
        self.sums = sums(self.ir) if choice in ("sum", "both") else {}
        self.multiple = choice in ("multiple", "both")

    def binary(self, v):
        if v.id in self.sums:
            left, right = self.ir.inputs(v)
            return self.temp(f"add nuw i64 {self.expr(left)}, {self.expr(right)}")
        if self.multiple and (parts := multiple(self.ir, v)):
            x, (factor, limit) = parts
            # Only this internal product wraps. Evaluate x exactly once.
            prod = self.temp(f"mul i64 {self.expr(x)}, {factor}")
            op = "ule" if v.tag == "==" else "ugt"
            return self.temp(f"icmp {op} i64 {prod}, {limit}")
        return super().binary(v)


def lower(text, choice, *, library=True):
    if choice not in CHOICES:
        raise ValueError(choice)
    graphs = optimize(text, compact=True, library=library)[1]
    return module(graphs, library, emitter=partial(Control, choice=choice))
