"""Experimental closed-program layout for lexical Array<i32> roots."""

from dataclasses import dataclass

from syntax01 import Node

ARRAY = "Array<i32>"


class Unsupported(Exception):
    pass


def nodes(x):
    if isinstance(x, Node):
        yield x
        yield from nodes(x.args)
    elif isinstance(x, (tuple, list)):
        for y in x:
            yield from nodes(y)


@dataclass
class Layout:
    roots: dict
    calls: list
    peak: int = 0


def summarize(c, name):
    """Report simultaneous roots relative to the function's entry depth."""
    _, params, result, body = c.fns[name]
    if ARRAY in params.values():
        raise Unsupported("owner parameter")
    moves = c.array_moves[name]
    if result == ARRAY:
        # A returned owner may keep exactly the first new lane live.
        first, last = body[0], body[-1]
        if (
            first.op not in ("var", "let")
            or first.args[2].op != "init"
            or first.args[2].args != (ARRAY,)
            or last.op != "return"
            or last.args[0].op != "id"
            or last.args[0].args[0] != first.args[0]
            or len(moves) != 1
            or moves[0] is not last.args[0]
            or sum(n.op == "return" for n in nodes(body)) != 1
        ):
            raise Unsupported("ambiguous owner result")
    elif moves:
        raise Unsupported("owner move")
    placements = {
        p["site"]: p["above"] for p in c.info[name]["placement"] if p["type"] == ARRAY
    }
    plan = Layout({}, [])

    def visit(rows, depth):
        for row in rows:
            scoped = row.op in ("if", "while", "loop")
            args = row.args[:1] if scoped else row.args
            binding = row.args[2] if row.op in ("var", "let") else None
            adds = 0
            for n in nodes(args):
                if n.op == "init" and n.args[0] == ARRAY:
                    if n is not binding or row.pos not in placements:
                        raise Unsupported("temporary array")
                    if placements[row.pos] is None:
                        plan.roots[row.pos] = depth
                        adds = 1
                if n.op == "call" and n.args[0].op == "id":
                    callee = n.args[0].args[0]
                    plan.calls.append((callee, depth))
                    if c.fns[callee][2] == ARRAY:
                        if n is not binding:
                            raise Unsupported("temporary owner result")
                        adds = 1
            depth += adds
            plan.peak = max(plan.peak, depth)
            if scoped:
                # The normal unwind also runs on return/break/continue.
                visit(row.args[1], depth)
                visit(row.args[2], depth)

    visit(body, 0)
    if set(plan.roots) != {p for p, parent in placements.items() if parent is None}:
        raise Unsupported("untracked root")
    return plan


def plan_program(c):
    """Propagate min/max caller depths in topological order, without cloning."""
    depths = {"main": (0, 0)}
    layouts = {}
    peak = 0
    report = {"original": c.lanes[ARRAY]}
    c.info["main"]["static_lanes"] = report
    try:
        # The normal compiler visits every callee before its callers.
        for name in reversed(c.done):
            if name not in depths:
                continue
            lo, hi = depths[name]
            layout = summarize(c, name)
            layouts[name] = layout
            peak = max(peak, hi + layout.peak)
            for callee, offset in layout.calls:
                start, end = lo + offset, hi + offset
                a, b = depths.get(callee, (start, end))
                depths[callee] = min(start, a), max(end, b)
    except Unsupported as exc:
        report["fallback"] = f"{name}: {exc}"
        return {}, None
    if not peak or peak > c.lanes[ARRAY]:
        report["fallback"] = "no bounded roots"
        return {}, None

    fixed = {}
    total = 0
    for name, layout in layouts.items():
        lo, hi = depths[name]
        total += len(layout.roots)
        c.info[name]["entry_depth"] = [lo, hi]
        if lo != hi:
            continue
        for site, offset in layout.roots.items():
            fixed[site] = lo + offset
    report.update(peak=peak, fixed=len(fixed), dynamic=total - len(fixed))
    return fixed, peak


def lower(c, library):
    """Resolve validated root sites after all callers have been seen.

    Keep the cached bodies generic so a later library build is independent.
    Only specialize the original root in its declaring function. In particular
    synthetic opens from fused calls can carry another function's source site.
    """
    for info in c.info.values():
        info.pop("entry_depth", None)
        info.pop("static_lanes", None)
        for placement in info["placement"]:
            placement.pop("lane", None)
    if library:
        return c.done.values(), None
    fixed, peak = plan_program(c)
    bodies = []
    for name, body in c.done.items():
        for p in c.info[name]["placement"]:
            site = p["site"]
            if p["type"] == ARRAY and site in fixed:
                lane = p["lane"] = fixed[site]
                root = f'open_Array_0_i32(NULL,"{site}")'
                direct = f'open_Array_0_i32(at_Array_0_i32({lane},"{site}"),"{site}")'
                # Specialize both the guarded and the baseline implementation.
                body = body.replace(root, direct)
        bodies.append(body)
    return bodies, peak
