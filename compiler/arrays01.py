"""Experimental fixed storage for private lockstep Array<i32> roots."""

from lanes01 import ARRAY, nodes
from ranges01 import Unknown, binary, increment, method, name, need, number

LIMIT = 128
BUDGET = 4096  # i32 cells per function, including mutually exclusive branches


def length(x, source):
    need(x.op == "field" and x.args[1] == "len" and name(x.args[0]) == source)


def source_limit(first, source):
    try:
        need(first.op == "if")
        cond, yes, no = first.args
        need(not no and len(yes) == 1 and yes[0].op == "return")
        x, n = binary(cond, ">")
        length(x, source)
        return number(n)
    except Unknown:
        return None


def analyze(body, source, f):
    # Every constructor must be part of a recognized group. No callees,
    # aliases, child frames or other methods can observe the reserved top.
    need(
        f.placement
        and all(p["type"] == ARRAY and p["above"] is None for p in f.placement)
    )
    groups = []
    fills = []
    calls = set()
    owners = set()
    allowed = set()

    def visit(rows):
        i = 0
        while i < len(rows):
            row = rows[i]
            if row.op in ("if", "while", "loop"):
                visit(row.args[1])
                visit(row.args[2])
            if row.op != "var" or row.args[2].op != "init":
                i += 1
                continue
            sites = {}
            while (
                i < len(rows) and rows[i].op == "var" and rows[i].args[2].op == "init"
            ):
                key, _, init = rows[i].args
                need(init.args == (ARRAY,) and key not in sites)
                sites[key] = rows[i].pos
                i += 1
            owners.update(sites)
            need(
                i + 1 < len(rows) and rows[i].op == "var" and rows[i + 1].op == "while"
            )
            counter, _, start = rows[i].args
            need(number(start) == 0)
            cond, steps, other = rows[i + 1].args
            lhs, rhs = binary(cond, "<")
            need(name(lhs) == counter and not other and steps)
            length(rhs, source)
            increment(steps[-1], counter)
            pushes = steps[:-1]
            if pushes and pushes[0].op == "let":
                pushes = pushes[1:]
            need(len(pushes) == len(sites))
            for stmt in pushes:
                need(stmt.op == "do" and stmt.args[0].op == "call")
                key, _ = method(stmt, "push")
                call = stmt.args[0]
                need(key in sites and call.pos in f.buffer_pushes)
                allowed.add(id(call.args[0].args[0]))
                calls.add(id(call))
                groups.append((key, sites.pop(key), call.pos))
            fills.append((rows, i))
            i += 2

    visit(body)
    need(len(groups) == len(f.placement))
    for n in nodes(body):
        if n.op == "call":
            need(id(n) in calls)
        if n.op == "index" or (n.op == "field" and n.args[1] == "len"):
            allowed.add(id(n.args[0]))
        if n.op == "id" and n.args[0] in owners:
            need(id(n) in allowed)
    return groups, fills


def specialize(c, key, f, args):
    _, params, result, body = c.fns[key]
    if list(params.values()) != ["&Array<i32>"] or result != "i32" or not body:
        return
    source = next(iter(params))
    try:
        plan, fills = analyze(body, source, f)
    except Unknown:
        return
    bound = source_limit(body[0], source)
    fixed = bound is not None and bound <= LIMIT
    cap = max(1, bound) if fixed else LIMIT
    compact = c.array_layout == "auto"
    if cap * len(plan) > BUDGET:
        return
    n = f"v_{source}->len"
    guard = (
        f"NOVA_LIMIT(int32_t) < {cap}"
        if fixed
        else f"{n} > {cap} || {n} > NOVA_LIMIT(int32_t)"
    )
    if c.array_layout == "reserve" and not fixed:
        # Without a separate buffer, only the real stack limit matters.
        guard = f"{n} > NOVA_LIMIT(int32_t)"
        cap = None
    lines = f.lines.copy()
    for j, (owner, site, push) in enumerate(plan):
        decl = f.buffer_sites[site]
        if compact:
            lines[decl] += (
                f"\nstatic int32_t compact_{j}[{cap}];\nv_{owner}.data = compact_{j};"
            )
        # Root, no aliases. The original open/leave and all numeric traps stay.
        lines[decl] += f'\nresize_frame(v_{owner}.frame,{n},"{push}");'
        lines[f.buffer_pushes[push]] = ""
    if c.array_math:
        from arraymath01 import lower

        optimized = lower(lines, f.statement_lines, source, fills, c.array_math)
        if optimized:
            c.info[key]["array_math"] = optimized
    slow = c.done[key].replace(f" fn_{key}(", f" grow_{key}(", 1)
    c.done[key] = (
        "static "
        + slow
        + f"int32_t fn_{key}({args}) {{\n"
        + f"if ({guard}) return grow_{key}(v_{source});\n"
        + "\n".join(lines)
        + "\n}\n"
    )
    c.info[key]["array_layout"] = {
        "roots": len(plan),
        "cap": cap,
        "fixed": fixed,
        "compact": compact,
    }
