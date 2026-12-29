"""Private C11 study: inline a closed, bounded transition only at state-carrying calls."""
from dataclasses import dataclass
import re

from compiler01 import Compiler, ctype
from diagnostics01 import nodes

SCALAR = {"usize", "i32", "bool"}
STRAIGHT = {"assign", "if", "return", "let", "var", "literal", "id",
            "binary", "unary", "call", "field", "record"}
# Only generated C function tokens. No novel evaluation or arithmetic in this pass.
CALL = re.compile(r"\bfn_(\w+)\(")
# Recognise this narrow producer's one-line C loop, not a general C parser.
BRIDGE = re.compile(r"^[ \t]*for \([^\n]*\) (\w+) = fn_(\w+)\(\1(?:,|\))", re.M)
FLAT = "__attribute__((flatten)) "
FORCE = "static inline __attribute__((always_inline)) "


@dataclass(frozen=True)
class Body:
    cost: int
    depth: int
    children: tuple


def closed(c, limit, depth):
    """Checked DAG in compiler emission order. Count repeated calls with multiplicity."""
    known = {}
    plain = SCALAR | {k for k, fields in c.records.items()
                      if k not in c.entities and set(fields.values()) <= SCALAR}
    for key, definition in c.done.items():
        _, params, ret, statements = c.fns[key]
        if ret not in plain or not set(params.values()) <= plain:
            continue
        if not definition.startswith(f"{ctype(ret)} fn_{key}("):
            continue
        if not definition.endswith("\n}\n"):
            continue
        body = list(nodes(statements))
        if any(node.op not in STRAIGHT for node in body):
            continue
        calls = [node for node in body if node.op == "call"]
        if any(node.args[0].op != "id" for node in calls):
            continue
        children = tuple(node.args[0].args[0] for node in calls)
        if sorted(CALL.findall(definition)[1:]) != sorted(children):
            continue
        if not all(name in known for name in children):
            continue
        lines = definition.count("\n") + sum(known[x].cost for x in children)
        height = 1 + max((known[x].depth for x in children), default=0)
        if lines <= limit and height <= depth:
            known[key] = Body(lines, height, children)
    return known


def roots(c, known):
    """At least three word fields. No dependence on source/field names or field order."""
    for k in known:
        _, params, ret, _ = c.fns[k]
        if ret in c.records and next(iter(params.values()), None) == ret:
            if sum(t == "usize" for t in c.records[ret].values()) >= 3:
                yield k


def owners(c, targets):
    """Detect x = F(x, ...) in Nova loop bodies from checked syntax, prior to C editing."""
    for k in c.done:
        calls = set()
        for loop in nodes(c.fns[k][3]):
            if loop.op not in ("while", "loop"):
                continue
            for node in nodes(loop.args[1]):
                if node.op != "assign":
                    continue
                left, right = node.args
                if left.op != "id" or right.op != "call":
                    continue
                func, args = right.args
                if func.op == "id" and func.args[0] in targets and args:
                    if args[0].op == "id" and left.args == args[0].args:
                        calls.add(func.args[0])
        if calls:
            yield k, calls


def clone_name(key):
    return "nv_transfer_" + key


def redirect(src, selected):
    def change(m):
        return clone_name(m[1])+"(" if m[1] in selected else m[0]
    return CALL.sub(change, src)


def transform(c, code, bridge="", *, mode="clone", limit=8192, depth=16, budget=32768):
    """Input c.build(library=True) and, optionally, one generated bridge in this TU.

    The official functions retain their names, ABI, typed checks and unselected calls.
    Scope modes 'flat' and 'clone' include Nova owners and an optional generated bridge.
    """
    assert mode in ("base", "clone", "flat", "bridge", "owner", "entry")
    original = code + bridge
    if mode == "base" or not c.done or c.static_lanes or c.loop_ir:
        return original, {}
    bodies = "".join(c.done.values())
    if not code.endswith(bodies) or 'nv_transfer_' in original:
        return original, {}
    known = closed(c, limit, depth)
    targets = set(roots(c, known))
    plan = dict(owners(c, targets))
    if mode == "bridge":
        plan.clear()
    matches = BRIDGE.findall(bridge)
    if mode != "owner" and len(matches) == 1 and matches[0][1] in targets:
        plan[None] = {matches[0][1]}
    accepted = {}
    for owner, selected in plan.items():
        text = bridge if owner is None else c.done[owner]
        calls = CALL.findall(text)
        total = sum(known[k].cost for k in calls if k in selected)
        if 0 < total <= budget:
            accepted[owner] = selected
            budget -= total
    if not accepted:
        return original, {}
    mark = set().union(*accepted.values())
    if mode in ("flat", "bridge"):
        # Attribution control. Not recommended for arbitrary owners with other calls.
        mark.clear()
    elif mode != "entry":
        for key in reversed(c.done):
            if key in mark:
                mark.update(known[key].children)
    chunks = [code[:-len(bodies)]]
    for k, body in [*c.done.items(), (None, bridge)]:
        if k in accepted:
            if mode in ("flat", "bridge"):
                body = FLAT + body
            else:
                body = redirect(body, accepted[k])
        chunks.append(body)
        if k is not None and k in mark:
            attr = FORCE if mode != "entry" else "static inline __attribute__((always_inline,flatten)) "
            chunks.append(attr + redirect(c.done[k], mark))
    audit = {k or "<bridge>": {x: (known[x].cost, known[x].depth) for x in sorted(v)}
             for k,v in accepted.items()}
    return "".join(chunks), audit


def emit(text, bridge="", **options):
    c = Compiler(text, opt_ranges=True)
    return transform(c, c.build(library=True), bridge, **options)
