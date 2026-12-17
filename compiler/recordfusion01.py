"""Fuse a stable record filter and a checked keyed sum after type checking."""

from ranges01 import Unknown, binary, increment, method, name, need, number


def field(expr, owner):
    need(expr.op == "field" and name(expr.args[0]) == owner)
    return expr.args[1]


def each(start, loop, array):
    need(start.op == "var" and loop.op == "while")
    counter, typ, zero = start.args
    need(typ == "usize" and number(zero) == 0)
    cond, steps, other = loop.args
    left, right = binary(cond, "<")
    need(name(left) == counter and field(right, array) == "len")
    need(len(steps) == 3 and not other)
    load, action, step = steps
    increment(step, counter)
    need(load.op == "let")
    read = load.args[2]
    need(read.op == "index" and name(read.args[0]) == array)
    need(name(read.args[1]) == counter)
    return load.args[0], action


def group(expr, dest, item):
    need(expr.op == "index" and name(expr.args[0]) == dest)
    return field(expr.args[1], item)


def recognize(params, result, body, records):
    need(result == "void" and len(params) == 2 and len(body) == 5)
    (source, src), (dest, dst) = params.items()
    need(src.startswith("&Array<") and dst in ("&mut Array<usize>", "&mut Array<i32>"))
    record = src.removeprefix("&Array<").removesuffix(">")
    need(record in records)
    decl, i, first, j, second = body
    need(decl.op == "var" and decl.args[2].op == "init")
    need(decl.args[2].args == (src[1:],))
    tmp = decl.args[0]
    a, branch = each(i, first, source)
    b, update = each(j, second, tmp)
    need(branch.op == "if" and update.op == "assign")
    cond, yes, no = branch.args
    need(not no and len(yes) == 1 and cond.op == "binary")
    op, col, threshold = cond.args
    need(op in ("==", "!=", "<", ">", "<=", ">="))
    need(records[record].get(field(col, a)) in ("usize", "i32"))
    number(threshold)
    target, value = method(yes[0], "push")
    need(target == tmp and name(value) == a)
    # No user calls, other reads, mutations or observable indices. The
    # consumer can only observe the current record and the output buckets.
    left, right = binary(update.args[1], "+")
    key = group(update.args[0], dest, b)
    need(group(left, dest, b) == key)
    field(right, b)
    return source, record, tmp, a, b, yes[0], update


def lower(params, result, body, records, f):
    try:
        source, record, tmp, a, b, push, update = recognize(
            params, result, body, records
        )
    except Unknown:
        return None
    lines, spans = f.lines, f.statement_lines
    start = spans[id(body[1])][0]
    end = spans[id(body[2])][1]
    stop = spans[id(body[4])][1]
    p, q = spans[id(push)]
    u, v = spans[id(update)]
    bind = [] if a == b else [f"{f.ct(record)} v_{b} = v_{a};"]
    fast = lines[start:p] + bind + lines[u:v] + lines[q:end]
    # Open and close the original frame unconditionally. Only reorder when
    # *all* rows would fit. Otherwise capacity may trap before the first sum.
    frame = f"v_{tmp}.frame"
    guard = f"v_{source}->len <= {frame}.stack->capacity - {frame}.mark"
    return (
        lines[:start]
        + [f"if ({guard}) {{"]
        + fast
        + ["} else {"]
        + lines[start:stop]
        + ["}"]
        + lines[stop:]
    )
