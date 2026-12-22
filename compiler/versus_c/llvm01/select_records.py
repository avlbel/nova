"""Experimental fusion of a private record selection and a scalar fold."""

from flow01 import Keep, require, rows, tree
from propagate01 import Output

SCALARS = ("i32", "usize", "bool")


def read(node, binding):
    return node.op == "id" and node.root == binding.id


def zero(ir, node):
    if node.op != "var" or node.type != "usize":
        return False
    (start,) = ir.inputs(node)
    return start.op == "literal" and start.tag == "0"


def step(ir, expr, counter):
    if expr.op != "binary" or expr.tag != "+":
        return False
    lhs, rhs = ir.inputs(expr)
    return read(lhs, counter) and rhs.op == "literal" and rhs.tag == "1"


def counted(ir, node, source, counter, *, ahead=False):
    require(node.op == "while" and zero(ir, counter), "counter")
    (test,) = ir.inputs(node)
    require(test.op == "binary" and test.tag == "<", "loop test")
    left, bound = ir.inputs(test)
    require(step(ir, left, counter) if ahead else read(left, counter), "offset")
    require(
        bound.op == "field"
        and bound.tag == "len"
        and read(ir.inputs(bound)[0], source),
        "extent",
    )
    body = rows(ir, node.regions[0])
    require(len(body) >= 3, "loop body")
    item, *actions, last = body
    require(item.op == "let" and last.op == "assign", "load and advance")
    (access,) = ir.inputs(item)
    require(access.op == "index", "element")
    base, index = ir.inputs(access)
    require(read(base, source) and read(index, counter), "position")
    value, target = ir.inputs(last)
    require(read(target, counter) and step(ir, value, counter), "advance")
    return item, actions


def producer(ir, array, tmp, counter, node):
    row, body = counted(ir, node, array, counter, ahead=True)
    require(len(body) == 1 and body[0].op == "if", "selection")
    branch = body[0]
    yes = rows(ir, branch.regions[0])
    require(
        len(yes) == 1
        and yes[0].op == "do"
        and not any(rows(ir, k) for k in branch.regions[1:]),
        "single push",
    )
    (push,) = ir.inputs(yes[0])
    require(push.op == "method" and push.tag == "push", "push")
    output, value = ir.inputs(push)
    require(read(output, tmp) and read(value, row), "record identity")
    (test,) = ir.inputs(branch)
    require(test.op == "binary" and test.tag in ("<", ">", "==", "!="), "comparison")
    left, right = ir.inputs(test)
    require(
        left.op == right.op == "field" and left.type == right.type == "i32",
        "signed fields",
    )
    require(read(ir.inputs(left)[0], row), "current")
    (access,) = ir.inputs(right)
    require(access.op == "index", "next")
    base, index = ir.inputs(access)
    require(read(base, array) and step(ir, index, counter), "neighbor")
    return left.tag, test.tag, right.tag, push.site


def consumer(ir, tmp, initial, node, result):
    index, *states = initial
    row, actions = counted(ir, node, tmp, index)
    roots = {s.id for s in states}
    for state in states:
        require(
            state.op == "var"
            and state.type in SCALARS
            and ir.inputs(state)[0].op == "literal",
            "scalar initial value",
        )
    for action in actions:
        require(action.op == "assign", "scalar assignment")
        rhs, dst = ir.inputs(action)
        require(dst.op == "id" and dst.root in roots, "observable write")
        for value in tree(ir, rhs):
            require(value.op in ("id", "literal", "binary", "unary", "field"), "effect")
            if value.op == "id":
                require(value.root in roots or read(value, row), "escaping use")
            if value.op == "field":
                require(
                    read(ir.inputs(value)[0], row) and value.type in SCALARS, "field"
                )
    require(result.op == "return" and len(result.inputs) == 1, "result")
    for value in tree(ir, ir.inputs(result)[0]):
        require(
            value.op == "record" or (value.op == "id" and value.root in roots),
            "visible result",
        )
    return row, actions


def unit_count(ir, initial, actions, result):
    if len(initial) != 2 or len(actions) != 1 or not zero(ir, initial[1]):
        return None
    acc = initial[1]
    add, target = ir.inputs(actions[0])
    if read(target, acc) and step(ir, add, acc) and read(ir.inputs(result)[0], acc):
        return add
    return None


def plan(ir, f, variant=None):
    args = [v for v in ir.ops if v.op == "param"]
    require(len(args) == 1 and args[0].type.startswith("&Array<"), "immutable input")
    source = args[0]
    top = rows(ir, 0)
    require(len(top) >= 7, "two loops")
    tmp, counter, first, *initial, second, result = top
    require(
        tmp.op == "var"
        and tmp.type == source.type[1:]
        and ir.inputs(tmp)[0].op == "init",
        "private array",
    )
    record = source.type[7:-1]
    fields = ir.f.comp.records.get(record)
    require(fields and all(x in SCALARS for x in fields.values()), "plain record")
    lhs, op, rhs, site = producer(ir, source, tmp, counter, first)
    row, actions = consumer(ir, tmp, initial, second, result)

    # Reuse the checked consumer expressions verbatim, including arithmetic traps.
    def span(stmt):
        return f.statement_lines[ir.sites[stmt.id]]

    code = f.lines
    start = span(counter)[0]
    init = span(initial[0])[0]
    fold = span(second)[0]
    end = span(second)[1]
    array = f"v_{source.tag}"
    frame = f"v_{tmp.tag}.frame"
    condition = f"v_{row.tag}.f_{lhs} {op} {array}->data[nova_select_i+1].f_{rhs}"
    fold_lines = code[span(actions[0])[0] : span(actions[-1])[1]]
    info = {}
    addition = unit_count(ir, initial, actions, result) if variant else None
    if addition:
        info["count_site"] = addition.site
        if variant == "guardless":
            # Use only the site of the proven addition, never the loop advances.
            (idx,) = [
                i
                for i, site_id in f.arithmetic_sites.items()
                if site_id == ir.sites[addition.id]
            ]
            lo, hi = span(actions[0])
            assert lo <= idx < hi
            fold_lines[idx - lo] = ""
        elif variant == "predicate":
            fold_lines = [f"v_{initial[1].tag} += (size_t)({condition});"]
        elif not callable(variant):
            raise ValueError(variant)
    if not addition or variant != "predicate":
        fold_lines = [f"if ({condition}) {{", *fold_lines, "}"]
    if addition and callable(variant):
        loop = variant(fields, f.ct(record), array, f"v_{initial[1].tag}", lhs, op, rhs)
    else:
        loop = [
            "for (size_t nova_select_i=0; nova_select_i+1<nova_select_n; ++nova_select_i) {",
            f"const {f.ct(record)} v_{row.tag}={array}->data[nova_select_i];",
            *fold_lines,
            "}",
        ]
    combined = [
        *code[:start],
        *code[init:fold],
        f"const size_t nova_select_n = {array}->len;",
        f"if (nova_select_n - (nova_select_n != 0) <= {frame}.stack->capacity - {frame}.mark) {{",
        *loop,
        "} else {",
        *code[start:init],
        *code[fold:end],
        "}",
        *code[end:],
    ]
    return combined, dict(
        source=source.tag,
        temporary=tmp.tag,
        push=site,
        fold=second.site,
        guard="max(len-1,0) <= free",
        accumulators=len(initial) - 1,
        **info,
    )


class SelectionOutput(Output):
    def checked_function(self, k, params, ret, body):
        f = super().checked_function(k, params, ret, body)
        if self._store_plan(k) is not None:
            return f
        try:
            code, details = plan(self.graphs[k], f, self.variant)
        except Keep as reason:
            self.trace[k]["selection"] = {"reason": str(reason)}
        else:
            f.lines[:] = code
            self.trace[k].update(fused=True, selection=details)
        return f
