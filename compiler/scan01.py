"""Experimental byte scans over immutable String parameters."""

from compact01 import nodes


def binary(expr, op):
    if expr.op == "binary" and expr.args[0] == op:
        return expr.args[1:]
    return None, None


def named(expr, name):
    return expr is not None and expr.op == "id" and expr.args[0] == name


def byte_read(expr, index):
    if expr.op == "call":
        head, args = expr.args
        if head.op == "field" and len(args) == 1 and named(args[0], index):
            text, method = head.args
            if text.op == "id" and method == "byte":
                return text.args[0]


def exits_on(stmt, op):
    if stmt.op != "if":
        return False
    _, yes, no = stmt.args
    if no or len(yes) != 1 or yes[0].op != op:
        return False
    if op == "return":
        v = yes[0].args[0]
        return v is not None and v.op == "literal" and v.args == ("false",)
    return True


def scan_loop(stmt, lengths):
    # Only skip iterations whose sole effect is incrementing a usize.
    cond, body, _ = stmt.args
    if len(body) not in (1, 3, 4) or body[-1].op != "assign":
        return
    dst, rhs = body[-1].args
    if dst.op != "id":
        return
    index = dst.args[0]
    left, step = binary(rhs, "+")
    if not named(left, index) or step.op != "literal" or step.args != ("1",):
        return
    below = None
    if len(body) == 1:
        limit, test = binary(cond, "&&")
        if test is None:
            return
        read, value = binary(test, "!=")
        if read is None:
            return
        values = [value]
    else:
        limit = cond
        load, stop = body[:2]
        if load.op != "let" or not exits_on(stop, "break"):
            return
        name, typ, read = load.args
        pair, third = binary(stop.args[0], "||")
        if typ or pair is None:
            return
        first, second = binary(pair, "||")
        if first is None:
            return
        values = []
        if len(body) == 4:
            if not exits_on(body[2], "return"):
                return
            tests = (first, second, third, body[2].args[0])
        else:
            local, value = binary(third, "<")
            if not named(local, name) or value.op != "literal":
                return
            below = value.args[0]
            if not below.isdecimal() or not 0 < int(below) <= 255:
                return
            tests = (first, second)
        for test in tests:
            local, value = binary(test, "==")
            if not named(local, name):
                return
            values.append(value)
    cursor, bound = binary(limit, "<")
    if not named(cursor, index) or bound.op != "id":
        return
    text = byte_read(read, index)
    if not text or lengths.get(bound.args[0]) != text:
        return
    if not all(
        x.op == "literal" and x.args[0].isdecimal() and int(x.args[0]) < 256
        for x in values
    ):
        return
    stops = [int(x.args[0]) for x in values]
    if len(set(stops)) == len(stops):
        plan = {"text": text, "index": index, "stops": stops, "site": stmt.pos}
        if below is not None:
            plan["below"] = int(below)
        return plan


def scans(params, body):
    # A cached bit belongs to a single immutable String parameter throughout
    # the call. Accept only preceding top-level immutable lengths.
    lengths = {}
    found = {}
    for stmt in body:
        for loop in nodes(stmt):
            if loop.op == "while" and (plan := scan_loop(loop, lengths)):
                plan["cache"] = f"hits_{len(found)}"
                found[id(loop)] = plan
        if stmt.op == "let":
            name, _, expr = stmt.args
            if expr.op == "field" and expr.args[1] == "byte_len":
                obj = expr.args[0]
                if obj.op == "id" and params.get(obj.args[0]) == "String":
                    lengths[name] = obj.args[0]
    return found
