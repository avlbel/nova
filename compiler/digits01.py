"""Bounded signed digit recurrences on read-only record arrays (D127–D130)."""

from dataclasses import dataclass

from compiler01 import inner
from flow01 import Keep, require, rows
from propagate01 import Output
from selection01 import SCALARS, counted, read, zero, step

WINDOW = 1024


class RadixMismatch(Keep):
    """Preserve just the four right operands at the first rejection."""

    def __init__(self, operands):
        super().__init__("same radix")
        self.operands = [
            [v.site, int(v.tag) if v.op == "literal" else None] for v in operands
        ]


@dataclass(frozen=True)
class Digits:
    high: str
    low: str
    field: str
    radix: int


def binary(ir, node, op):
    require(node.op == "binary" and node.tag == op, "operator " + op)
    return ir.inputs(node)


def assignment(ir, stmt):
    require(stmt.op == "assign", "assignment")
    rhs, dst = ir.inputs(stmt)
    require(dst.op == "id", "direct update")
    return ir.ops[dst.root], rhs


def increase(ir, stmt):
    dst, rhs = assignment(ir, stmt)
    left, right = binary(ir, rhs, "+")
    require(read(left, dst), "accumulator identity")
    return dst, right


def digits(ir, row, body):
    hi, div = increase(ir, body[0])
    lo, rem = increase(ir, body[1])
    target, carry = increase(ir, body[2])
    final, reduce = assignment(ir, body[3])
    require(
        hi.id == target.id and lo.id == final.id and hi.id != lo.id, "digit bindings"
    )
    x, a = binary(ir, div, "/")
    y, b = binary(ir, rem, "%")
    u, c = binary(ir, carry, "/")
    v, d = binary(ir, reduce, "%")
    require(read(u, lo) and read(v, lo), "low binding")
    for value in (x, y):
        require(
            value.op == "field"
            and value.type == "i32"
            and read(ir.inputs(value)[0], row),
            "summand",
        )
    require(x.tag == y.tag, "same summand")
    operands = (a, b, c, d)
    # The checked i32 operands retain their original decimal spelling in IR.
    # Match the values used by C emission without folding any expressions.
    if a.op != "literal":
        raise RadixMismatch(operands)
    radix = int(a.tag)
    if not all(i.op == "literal" and int(i.tag) == radix for i in (b, c, d)):
        raise RadixMismatch(operands)
    require(2 <= radix <= 2**30 and radix & (radix - 1) == 0, "power of two")
    return Digits(hi.tag, lo.tag, x.tag, radix), (hi.id, lo.id)


def condition(ir, branch, source, index, row):
    require(
        branch.op == "if" and all(not rows(ir, k) for k in branch.regions[1:]),
        "one arm",
    )
    (test,) = ir.inputs(branch)
    require(test.op == "binary" and test.tag in ("<", ">", "==", "!="), "comparison")
    left, right = ir.inputs(test)
    require(
        left.op == right.op == "field" and left.type == right.type == "i32",
        "signed fields",
    )
    require(read(ir.inputs(left)[0], row), "current record")
    (access,) = ir.inputs(right)
    require(access.op == "index", "next record")
    base, offset = ir.inputs(access)
    require(read(base, source) and step(ir, offset, index), "next index")
    return left.tag, test.tag, right.tag


def match(ir):
    args = [v for v in ir.ops if v.op == "param"]
    require(len(args) == 1 and args[0].type.startswith("&Array<"), "immutable array")
    source = args[0]
    fields = ir.f.comp.records.get(inner(source.type))
    require(fields and all(x in SCALARS for x in fields.values()), "plain record")
    top = rows(ir, 0)
    require(len(top) >= 6, "local sums")
    count, index, *states, loop, result = top
    require(zero(ir, count) and zero(ir, index), "zero counters")
    for s in states:
        require(s.op == "var" and s.type == "i32", "signed digits")
        (init,) = ir.inputs(s)
        require(init.op == "literal" and init.tag == "0", "zero digits")
    row, actions = counted(ir, loop, source, index, ahead=True)
    require(len(actions) == 1, "one selection")
    predicate = condition(ir, actions[0], source, index, row)
    body = rows(ir, actions[0].regions[0])
    require(len(body) >= 5 and (len(body) - 1) % 4 == 0, "update groups")
    n, increment = assignment(ir, body[0])
    require(n.id == count.id and step(ir, increment, count), "unit counter")
    groups = []
    used = []
    for start in range(1, len(body), 4):
        pair, bindings = digits(ir, row, body[start : start + 4])
        groups.append(pair)
        used.extend(bindings)
    require(sorted(used) == sorted(s.id for s in states), "independent digits")
    require(result.op == "return" and len(result.inputs) == 1, "return")
    (record,) = ir.inputs(result)
    require(record.op == "record", "visible record")
    values = ir.inputs(record)
    require(
        all(v.op == "id" for v in values)
        and sorted(v.root for v in values) == sorted([*used, count.id]),
        "only reduced values",
    )
    return source, count, loop, predicate, groups


@dataclass(frozen=True)
class _Prefix:
    """C operands after matching. The suffix and the checked fallback stay in lower."""

    data: str
    take: str
    count: str
    groups: tuple[Digits, ...]
    open_digit: str
    totals: tuple[str, ...]
    partial: tuple[str, ...]

    def scan(self, extra=()):
        return [
            "for (size_t nv_i=0;nv_i<nv_stop;++nv_i) {",
            f"if ({self.take}) {{",
            *self.totals,
            *extra,
            "}",
            "}",
        ]

    def emit(self, closed_scan):
        # The standard open arm still needs the exact low-digit recurrence.
        closed = self.scan() if closed_scan is None else closed_scan(
            self.data, self.take, self.count, self.groups
        )
        return [
            f"if ({self.open_digit}) {{",
            *self.scan(self.partial),
            "} else {",
            *closed,
            "}",
        ]


def lower(ir, f, *, _closed_scan=None):
    """Keep the recognizer, guard, suffix, finalization and fallback common to C experiments."""
    source, count, loop, (lhs, op, rhs), groups = match(ir)
    # With k < R pairs the absolute sum is at most k * 2**31.
    # After k hits |high| <= ceil(abs(sum)/R) <= k*(2**31/R).
    # Both high additions fit, and |low + x%R| <= 2*(R-1).
    # D127 and D128 give the signed remainder and suffix invariants.
    start, end = f.statement_lines[ir.sites[loop.id]]
    data = f"v_{source.tag}->data"
    take = f"{data}[nv_i].f_{lhs} {op} {data}[nv_i+1].f_{rhs}"
    prefix = [
        f"const size_t nv_n=v_{source.tag}->len;",
        "const size_t nv_pairs=nv_n-(nv_n!=0);",
        f"if (nv_pairs < {min(g.radix for g in groups)}) {{",
        "size_t nv_stop=nv_pairs;",
    ]
    totals = [f"++v_{count.tag};"]
    remain = []
    update = []
    partial = []
    finish = []
    for i, g in enumerate(groups):
        high, low, x, r = (
            f"v_{g.high}",
            f"v_{g.low}",
            f"{data}[nv_i].f_{g.field}",
            g.radix,
        )
        total, d, a, b = (f"nv_{name}_{i}" for name in ("total", "delta", "a", "b"))
        prefix.append(f"int64_t {total}=0,{d}=0,{a}=0,{b}={r};")
        totals.append(f"{total}+={x};")
        remain.append(f"{a}+1<{b}")
        # Values at or above the old b have already chosen the negative sign.
        update.extend(
            [
                "{",
                f"{d} += {x}%{r};",
                f"const int64_t nv_max={d}<{b}?{d}:{b}-1;",
                f"if ({a}<nv_max) {a}=nv_max;",
                f"if ({b}>{d}+{r}) {b}={d}+{r};",
                f"if ({b}<={a}) {b}={a}+1;",
                "}",
            ]
        )
        partial.append(f"{low}=({low}+{x}%{r})%{r};")
        finish.extend(
            [
                "{",
                f"const int32_t nv_r=(int32_t)((uint64_t){total}&{r - 1});",
                f"{low}=(nv_r>={b} || (nv_r>{a} && {low}<0))?nv_r-{r}:nv_r;",
                f"{high}=(int32_t)(({total}-{low})/{r});",
                "}",
            ]
        )

    # For 0 < r = S mod R < R, a < r < b means the choice between
    # r and r-R inherits the sign from the as-yet unvisited prefix.
    # That prefix needs exact low digits only if the window ends early.
    open_digit = " || ".join(remain)
    bound = f"nv_pairs-nv_stop<{WINDOW} && "
    first = [
        f"while (nv_stop && {bound}({open_digit})) {{",
        "const size_t nv_i=--nv_stop;",
        f"if ({take}) {{",
        *totals,
        *update,
        "}",
        "}",
    ]
    forward = _Prefix(
        data, take, f"v_{count.tag}", tuple(groups), open_digit, tuple(totals), tuple(partial)
    )
    second = forward.emit(_closed_scan)
    code = [
        *f.lines[:start],
        *prefix,
        *first,
        *second,
        *finish,
        "} else {",
        *f.lines[start:end],
        "}",
        *f.lines[end:],
    ]
    return code, dict(
        applied=True,
        loop=loop.site,
        variant="window",
        source=source.tag,
        comparison=dict(current=lhs, operator=op, following=rhs),
        fields=[g.field for g in groups],
        radices=[g.radix for g in groups],
        pair_limit_exclusive=min(g.radix for g in groups),
        window_pairs=WINDOW,
        fallback="checked",
    )


class DigitOutput(Output):
    def checked_function(self, k, params, ret, body):
        f = super().checked_function(k, params, ret, body)
        if self._store_plan(k) is not None:
            self.trace[k]["digits"] = {"applied": False, "reason": "compact_store"}
            return f
        try:
            code, details = lower(self.graphs[k], f)
        except Keep as reason:
            info = {"applied": False, "reason": str(reason)}
            if isinstance(reason, RadixMismatch):
                info["operands"] = reason.operands
            self.trace[k]["digits"] = info
        else:
            f.lines[:] = code
            self.trace[k]["digits"] = details
        return f
