"""Conservative proof for one non-escaping Store with a nonzero u32 id."""

from dataclasses import dataclass
from syntax01 import Node, simple


def nodes(x):
    if isinstance(x, Node):
        yield x
        yield from nodes(x.args)
    elif isinstance(x, (list, tuple)):
        for y in x:
            yield from nodes(y)


def writes(tree):
    return {s.args[0].args[0] for s in nodes(tree)
            if s.op == "assign" and s.args[0].op == "id"}


@dataclass(frozen=True)
class Plan:
    entity: str
    bounds: tuple


def payload_order(fields):
    """Stable groups for the C11 backend. Keep the two u32 header words adjacent."""
    # size_t first, then 4-byte aligned local links and i32, then byte flags.
    rank = {"usize": 0, "i32": 1, "bool": 2}
    payload = (k for k in fields if k not in ("key", "id"))
    return sorted(payload, key=lambda k: rank.get(fields[k], 1))


def plan_store(params, ret, body, records):
    """Run after type checking. No calls, aliases or external handle sources."""
    if ret not in simple | {"void"} or not set(params.values()) <= simple:
        return None
    stores = [s.args[2] for s in body if s.op in ("let", "var")
              and s.args[2].op == "init" and s.args[2].args[0].startswith("Store<")]
    if len(stores) != 1:
        return None
    store = stores[0]
    entity = store.args[0][6:-1]
    fields = records[entity]
    if fields.get("id") != "usize" or any(
        t not in simple and t != entity + "?" for t in fields.values()
    ):
        return None
    creates = {}
    for x in nodes(body):
        if x.op == "init" and x is not store and x.args[0] != f"Array<{entity}?>":
            return None
        if x.op == "record" and x.args[0] != entity:
            return None
        if x.op == "unary" and x.args[0].startswith("&"):
            return None
        if x.op == "call":
            head, args = x.args
            if head.op != "field" or head.args[1] == "set_id":
                return None
            if head.args[1] == "create":
                if args[0].op != "record":
                    return None
                creates[id(x)] = dict(args[0].args[1])["id"]
    if not creates:
        return None

    bounds = set()
    unchanged = {k for k, t in params.items() if t == "usize"} - writes(body)

    def visit(block, counter=None, bound=None):
        # Facts only flow forward in one basic block. Nested writes kill them.
        known = {}

        def proof(x):
            # None means unproved. A tuple lists required entry guards.
            if x.op == "literal" and x.args[0].isdecimal() and 0 < int(x.args[0]) < 2**32:
                return ()
            if x.op == "id":
                return known.get(x.args[0])
            if x.op == "binary" and x.args[0] == "+":
                _, left, right = x.args
                if (left.op == "id" and left.args[0] == counter
                        and right.op == "literal" and right.args[0] == "1"):
                    return (bound,)
            return None

        for s in block:
            a = s.args
            if s.op in ("if", "while", "loop"):
                cond, yes, no = a
                if s.op == "if":
                    visit(yes, counter, bound)
                    visit(no, counter, bound)
                elif s.op == "while" and cond.op == "binary" and cond.args[0] == "<":
                    _, i, n = cond.args
                    if (i.op == n.op == "id" and n.args[0] in unchanged
                            and i.args[0] not in writes(yes[:-1])):
                        # Exclude the final assignment (typically i = i + 1).
                        changes_last = yes and i.args[0] in writes(yes[-1])
                        visit(yes[:-1] if changes_last else yes, i.args[0], n.args[0])
                for name in writes(s):
                    known.pop(name, None)
                continue
            for x in nodes(s):
                if id(x) in creates:
                    result = proof(creates[id(x)])
                    if result is not None:
                        bounds.update(result)
                        del creates[id(x)]
            if s.op in ("let", "var"):
                known[a[0]] = proof(a[2])
            elif s.op == "assign" and a[0].op == "id":
                known[a[0].args[0]] = proof(a[1])

    visit(body)
    return None if creates else Plan(entity, tuple(sorted(bounds)))
