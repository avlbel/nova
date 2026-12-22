"""Experimental, exact lowering of split signed sums on a bounded read-only loop."""

from dataclasses import dataclass

from select_trial import generate
from compiler01 import inner
from flow01 import Keep, require, rows
from propagate01 import Output
from selection01 import SCALARS, counted, read, zero, step

VARIANTS = ("safe", "forward", "reverse")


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
    require(
        all(i.op == "literal" and i.tag == a.tag for i in (a, b, c, d)), "same radix"
    )
    radix = int(a.tag)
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


def lower(ir, f, variant):
    source, count, loop, (lhs, op, rhs), groups = match(ir)
    start, end = f.statement_lines[ir.sites[loop.id]]
    data = f"v_{source.tag}->data"
    take = f"{data}[nv_i].f_{lhs} {op} {data}[nv_i+1].f_{rhs}"
    prefix = [
        f"const size_t nv_n=v_{source.tag}->len;",
        "const size_t nv_pairs=nv_n-(nv_n!=0);",
        f"if (nv_pairs < {min(g.radix for g in groups)}) {{",
    ]
    work = [f"++v_{count.tag};"]
    post = []
    repairs = []
    unresolved = []
    finish = []
    for i, g in enumerate(groups):
        high, low, x, r = (
            f"v_{g.high}",
            f"v_{g.low}",
            f"{data}[nv_i].f_{g.field}",
            g.radix,
        )
        total = f"nv_total_{i}"
        if variant == "safe":
            work.extend(
                [
                    f"{high} += {x} / {r};",
                    f"{low} += {x} % {r};",
                    f"{high} += {low} / {r};",
                    f"{low} %= {r};",
                ]
            )
            continue
        prefix.append(f"int64_t {total}=0;")
        work.append(f"{total} += {x};")
        if variant == "forward":
            work.append(f"{low}=({low}+{x}%{r})%{r};")
        else:
            assert variant == "reverse"
            need = f"nv_need_{i}"
            post.extend(
                [
                    f"{low}=(int32_t)((uint64_t){total} & {r - 1});",
                    f"int32_t {need}={low};",
                ]
            )
            unresolved.append(need)
            repairs.extend(
                [
                    f"if ({need}) {{",
                    f"const int32_t nv_t={need}-({x}%{r});",
                    f"if (nv_t >= {r}) {low}-={r};",
                    f"{need}=nv_t>0 && nv_t<{r} ? nv_t : 0;",
                    "}",
                ]
            )
        finish.append(f"{high}=(int32_t)(({total}-{low})/{r});")
    if unresolved:
        post.extend(
            [
                f"for (size_t nv_i=nv_pairs;nv_i && ({' || '.join(unresolved)});) {{",
                "--nv_i;",
                f"if ({take}) {{",
                *repairs,
                "}",
                "}",
            ]
        )
    code = [
        *f.lines[:start],
        *prefix,
        "for (size_t nv_i=0;nv_i<nv_pairs;++nv_i) {",
        f"if ({take}) {{",
        *work,
        "}",
        "}",
        *post,
        *finish,
        "} else {",
        *f.lines[start:end],
        "}",
        *f.lines[end:],
    ]
    return code, dict(
        loop=loop.site, radices=[g.radix for g in groups], variant=variant
    )


class SumOutput(Output):
    transform = staticmethod(lower)

    def checked_function(self, k, params, ret, body):
        f = super().checked_function(k, params, ret, body)
        if self._store_plan(k) is not None:
            return f
        try:
            code, details = self.transform(self.graphs[k], f, self.variant)
        except Keep as reason:
            self.trace[k]["digits"] = {"reason": str(reason)}
        else:
            f.lines[:] = code
            self.trace[k]["digits"] = details
        return f


def emit(text, variant):
    assert variant in VARIANTS
    return generate(text, variant, backend=SumOutput)
