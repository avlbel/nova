"""Fuse an independent scalar map and checked table sum on the proven path."""

from ranges01 import Unknown, binary, increment, method, name, need, number


def zero(row):
    need(row.op == "var" and row.args[1] == "usize" and number(row.args[2]) == 0)
    return row.args[0]


def each(loop, counter):
    need(loop.op == "while")
    cond, steps, _ = loop.args
    left, right = binary(cond, "<")
    need(name(left) == counter and right.op == "field" and right.args[1] == "len")
    need(len(steps) == 2)
    increment(steps[1], counter)
    return name(right.args[0]), steps[0]


def recognize(rows, params, plan):
    need(len(rows) == 7)
    decl, i, first, total, j, second, ret = rows
    need(decl.op == "var" and decl.args[0] == plan.array and decl.args[2].op == "init")
    source, action = each(first, zero(i))
    need(params.get(source) == "&Array<usize>")
    target, call = method(action, "push")
    need(target == plan.array and call.op == "call")
    head, args = call.args
    need(head.op == "id" and len(args) == 1 and args[0].op == "index")
    need(name(args[0].args[0]) == source and name(args[0].args[1]) == zero(i))
    need(plan.calls.get(id(call), {}).get("total"))
    tmp, add = each(second, zero(j))
    acc = zero(total)
    need(tmp == target and add.op == "assign" and name(add.args[0]) == acc)
    left, read = binary(add.args[1], "+")
    need(name(left) == acc and read.op == "index" and id(read) in plan.indices)
    table, index = read.args
    need(params.get(name(table)) == "&Array<usize>" and index.op == "index")
    need(name(index.args[0]) == tmp and name(index.args[1]) == zero(j))
    need(ret.op == "return" and ret.args[0] and name(ret.args[0]) == acc)
    return source, name(head), name(table), acc, add.args[1].pos


def fuse(body, params, ret, plan, f):
    if not plan.array or ret != "usize":
        return False
    # Match the entire branch. No subsequent use of the buffer or counters.
    blocks = [body] + [r.args[1] for r in body if r.op == "if"]
    for rows in blocks:
        try:
            src, mapper, table, acc, pos = recognize(rows, params, plan)
        except Unknown:
            continue
        _, i, _, total, _, second, _ = rows
        spans = f.statement_lines
        start = spans[id(i)][0]
        stop = spans[id(second)][1]
        a, b = spans[id(total)]
        lines = f.lines
        # The original frame still opens. On insufficient capacity the original
        # producer must trap before the consumer can overflow its accumulator.
        frame = f"v_{plan.array}.frame"
        fast = f"""
if (v_{src}->len <= {frame}.stack->capacity - {frame}.mark) {{
    for (size_t cursor=0; cursor<v_{src}->len; ++cursor) {{
        size_t key=fn_{mapper}(v_{src}->data[cursor]);
        size_t weight=v_{table}->data[key];
        check(v_{acc} <= SIZE_MAX-weight,"overflow","{pos}");
        v_{acc} += weight;
    }}
}} else {{"""
        lines[start:stop] = lines[a:b] + [fast] + lines[start:a] + lines[b:stop] + ["}"]
        return True
    return False
