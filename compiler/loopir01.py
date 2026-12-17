"""Checked loop experiment. Normalize names and expressions before selecting a sink."""

from dataclasses import dataclass

FLIP = {"==": "==", "!=": "!=", "<": ">", ">": "<", "<=": ">=", ">=": "<="}
NOT = {"==": "!=", "!=": "==", "<": ">=", ">": "<=", "<=": ">", ">=": "<"}


@dataclass(frozen=True)
class Loop:
    """Full input, zero-based ascending induction, one observable result."""

    op: str
    element: str
    test: str = ""
    constant: int = 0


class Unsupported(Exception):
    pass


def require(ok):
    if not ok:
        raise Unsupported


def recognize(params, result, body):
    """Only called on an already validated function. A miss keeps its original C."""
    try:
        return normalize(params, result, body)
    except Unsupported:
        return None


def normalize(params, result, body, *, stage=False):
    types = list(params.values())
    require(len(types) in (1, 2) and types[0] in ("String", "&Array<i32>"))
    byte = types[0] == "String"
    elem = "u8" if byte else "i32"
    write = len(types) == 2
    require(not write or (not byte and types[1] == "&mut Array<i32>"))
    require(len(body) >= 3 and body[-2].op == "while" and body[-1].op == "return")
    producer = stage and result == "Array<i32>"
    require(producer or result in ("usize", "i32"))
    if producer:
        require(types == ["&Array<i32>"] and body[0].op == "var")
        output, _, init = body[0].args
        require(init.op == "init" and init.args == ("Array<i32>",))
        body = body[1:]
    src = next(iter(params))
    dest = list(params)[1] if write else None
    length = "byte_len" if byte else "len"
    env = {}
    variables = {}

    # Only total expressions may be substituted. User identifiers cannot
    # collide with the internal markers, which start with a dollar sign.
    def expr(node):
        require(node is not None)
        a = node.args
        if node.op == "id":
            return env.get(a[0], a[0])
        if node.op == "literal":
            require(a[0].isdecimal())
            return int(a[0])
        if node.op == "field":
            require(a[1] == length and expr(a[0]) == src)
            return "$n"
        if node.op == "index":
            require(expr(a[1]) == "$i")
            require(not byte and expr(a[0]) == src)
            return "$x"
        if node.op == "call":
            head, args = a
            require(
                byte
                and head.op == "field"
                and head.args[1] == "byte"
                and len(args) == 1
            )
            require(expr(head.args[0]) == src and expr(args[0]) == "$i")
            return "$x"
        if node.op == "binary":
            op, left, right = a
            l, r = expr(left), expr(right)
            if op in FLIP and (r == "$x" or (l == "$n" and r == "$i")):
                return (FLIP[op], r, l)
            if op == "+" and isinstance(l, int):
                return (op, r, l)
            return (op, l, r)
        raise Unsupported

    for stmt in body[:-2]:
        require(stmt.op in ("let", "var"))
        name, t, init = stmt.args
        value = expr(init)
        if stmt.op == "let":
            require(stmt.args[1] is None)
            require(value == "$n" or isinstance(value, int))
            env[name] = value
        else:
            require(t in ("usize", "i32") and value == 0)
            variables[name] = t

    cond, steps, _ = body[-2].args
    require(steps and steps[-1].op == "assign")
    target, step = steps[-1].args
    require(target.op == "id")
    idx = target.args[0]
    require(variables.pop(idx, None) == "usize")
    env[idx] = "$i"
    require(expr(step) == ("+", "$i", 1))
    require(len(variables) <= 1)
    acc = next(iter(variables), None)
    if acc:
        env[acc] = "$acc"
    final = expr(body[-1].args[0])
    test = expr(cond)
    stop = None
    if isinstance(test, tuple) and test[0] == "&&":
        _, test, stop = test
    require(test == ("<", "$i", "$n"))
    actions = []
    for stmt in steps[:-1]:
        if stmt.op == "let":
            require(stmt.args[1] is None)
            require(not actions)
            name, _, value = stmt.args
            require(expr(value) == "$x")
            env[name] = "$x"
        else:
            actions.append(stmt)

    def predicate(kind, condition, invert=False):
        require(isinstance(condition, tuple))
        op, left, right = condition
        require(op in FLIP and left == "$x" and isinstance(right, int))
        require(0 <= right <= (255 if byte else 2147483647))
        return Loop(kind, elem, NOT[op] if invert else op, right)

    def store(stmt, index):
        require(write and stmt.op == "assign")
        dst, rhs = stmt.args
        require(
            dst.op == "index"
            and expr(dst.args[0]) == dest
            and expr(dst.args[1]) == index
        )
        return expr(rhs)

    if producer:
        require(stop is None and not acc and final == output and len(actions) == 1)
        action = actions[0]
        if action.op == "if":
            cond, yes, no = action.args
            require(not no and len(yes) == 1)
            pred = predicate("filter", expr(cond))
            action = yes[0]
        else:
            pred = None
        require(action.op == "do" and action.args[0].op == "call")
        method, args = action.args[0].args
        require(method.op == "field" and method.args[1] == "push" and len(args) == 1)
        require(expr(method.args[0]) == output)
        rhs = expr(args[0])
        if pred:
            require(rhs == "$x")
            return pred
        return addition(rhs)

    if stop is not None:
        require(not actions and not acc and not write and final == "$i")
        return predicate("scan", stop, True)
    require(len(actions) == 1)
    action = actions[0]
    if action.op == "assign":
        if stage and result == "i32" and acc and not byte and not write:
            lhs, rhs = action.args
            require(final == "$acc" and lhs.op == "id" and lhs.args[0] == acc)
            require(expr(rhs) in (("+", "$acc", "$x"), ("+", "$x", "$acc")))
            return Loop("reduce", elem, "checked_sum")
        require(not acc and final in ("$i", "$n"))
        return addition(store(action, "$i"))

    require(action.op == "if" and not action.args[2])
    condition = expr(action.args[0])
    block = action.args[1]
    require(block)
    if not acc:
        require(not write and len(block) == 1)
        if block[0].op == "break":
            require(final == "$i")
        else:
            require(
                block[0].op == "return"
                and expr(block[0].args[0]) == "$i"
                and final in ("$n", "$i")
            )
        return predicate("scan", condition)
    require(final == "$acc" and variables[acc] == result)
    require(len(block) == 1 + int(write) and block[-1].op == "assign")
    lhs, rhs = block[-1].args
    require(lhs.op == "id" and lhs.args[0] == acc)
    if result == "i32":
        require(not byte and not write and expr(rhs) == "$x")
        require(isinstance(condition, tuple) and condition[1:] == ("$x", "$acc"))
        require(condition[0] in ("<", "<=", ">", ">="))
        return Loop("reduce", elem, "max" if condition[0][0] == ">" else "min")
    require(expr(rhs) == ("+", "$acc", 1))
    if write:
        require(store(block[0], "$acc") == "$x")
    return predicate("filter" if write else "count", condition)


def addition(rhs):
    require(isinstance(rhs, tuple) and rhs[:2] == ("+", "$x"))
    require(isinstance(rhs[2], int) and 0 <= rhs[2] <= 2147483647)
    return Loop("map", "i32", "add", rhs[2])
