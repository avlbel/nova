"""Private control for a single externally selected Nova loop owner."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
if (ROOT / "cards.py").is_file():
    sys.path[:0] = [str(ROOT/"loops"), str(ROOT/"forms"), str(ROOT), str(ROOT.parents[1])]
from compiler01 import Compiler
from diagnostics01 import nodes
from carry_calls import CALL, FORCE, closed, owners, redirect, roots


def choose(c, code, owner, *, limit=8192, depth=16, budget=32768):
    """Use only the original, checked module. Ambiguous choices fall back to ordinary C."""
    if owner not in c.done or c.static_lanes or c.loop_ir or "nv_transfer_" in code:
        return code, {}
    bodies = "".join(c.done.values())
    if not code.endswith(bodies):
        return code, {}
    known = closed(c, limit, depth)
    sites = dict(owners(c, set(roots(c, known)))).get(owner, set())
    if len(sites) != 1:
        return code, {}
    key, = sites
    body_info = known[key]
    loops = sum(n.op in ("while", "loop") for n in nodes(c.fns[owner][3]))
    if body_info.cost > budget or loops != 1 or CALL.findall(c.done[owner]).count(key) != 1:
        return code, {}

    # The closed DAG is in callee-first order. Clone its reachable subset once.
    mark = {key}
    for k in reversed(known):
        if k in mark:
            mark.update(known[k].children)
    chunks = [code[:-len(bodies)]]
    for k, body in c.done.items():
        chunks.append(redirect(body, sites) if k == owner else body)
        if k in mark:
            chunks.append(FORCE + redirect(body, mark))
    return "".join(chunks), {owner: {key: (body_info.cost, body_info.depth)}}


def emit(text, owner, **limits):
    c = Compiler(text, opt_ranges=True)
    return choose(c, c.build(library=True), owner, **limits)
