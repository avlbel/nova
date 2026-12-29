"""Private study of a single owner and one or two forced levels of its transition."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "targeted"))
from targeted import choose as targeted
from carry_calls import CALL, FORCE, closed, owners, redirect, roots
from compiler01 import Compiler
from diagnostics01 import nodes

LEVELS = {"root": 1, "direct": 2}
ARMS = ("stock", "targeted", *LEVELS)


def choose(c, code, owner, *, levels=1, limit=8192, depth=16, budget=32768):
    """Check the whole tree as in targeted. Charge only the requested prefix to budget."""
    if levels not in (1, 2) or owner not in c.done or c.static_lanes or c.loop_ir:
        return code, {}
    bodies = "".join(c.done.values())
    if not code.endswith(bodies) or "nv_transfer_" in code:
        return code, {}
    known = closed(c, limit, depth)
    sites = dict(owners(c, set(roots(c, known)))).get(owner, set())
    loops = sum(n.op in ("while", "loop") for n in nodes(c.fns[owner][3]))
    if len(sites) != 1 or loops != 1:
        return code, {}
    key, = sites
    if CALL.findall(c.done[owner]).count(key) != 1:
        return code, {}

    children = known[key].children if levels == 2 else ()
    cost = sum(c.done[k].count("\n") for k in (key, *children))
    if cost > budget:
        return code, {}
    copies = {key, *children}
    chunks = [code[:-len(bodies)]]
    for k, body in c.done.items():
        chunks.append(redirect(body, sites) if k == owner else body)
        if k in copies:
            # A child may call another child. Never redirect that edge to its clone.
            chunks.append(FORCE + redirect(body, copies if k == key else {k}))
    return "".join(chunks), {owner: {key: (cost, 2 if children else 1)}}


def emit(text, owner, **options):
    c = Compiler(text, opt_ranges=True)
    return choose(c, c.build(library=True), owner, **options)


def units(text, task):
    """Four complete Wallet units, with the original adapter outside the pass."""
    from native_loop import wrapper
    c = Compiler(text, opt_ranges=True)
    stock = c.build(library=True)
    full, plan = targeted(c, stock, task)
    assert set(plan) == {task} and set(plan[task]) == {"apply_event"}
    code = {"stock": stock, "targeted": full}
    for arm, level in LEVELS.items():
        code[arm], picks = choose(c, stock, task, levels=level)
        assert set(picks) == {task} and picks[task]["apply_event"][1] == level
    bridge = "\n" + wrapper(task, True)
    exports = {"trial"} | {"fn_" + k for k in c.done}
    return {k: (v + bridge).encode() for k, v in code.items()}, exports
