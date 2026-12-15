"""Conservative proof for one non-escaping Store with a nonzero u32 id."""

from dataclasses import dataclass
from syntax01 import Node, simple
from intervals01 import ranged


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
    layout: str = "Local"

    @property
    def link(self):
        return "NLocalLink" if self.layout == "Local" else "NIndex"


def dense_keys(body, creates):
    """Prove that live keys are exactly [0, filled) and id == key + 1."""
    if len(creates) != 1:
        return False

    def successor(x, k):
        return (x.op == "binary" and x.args[0] == "+"
                and x.args[1].op == "id" and x.args[1].args == (k,)
                and x.args[2].op == "literal" and x.args[2].args == ("1",))

    for init, loop in zip(body, body[1:]):
        if init.op != "var" or loop.op != "while":
            continue
        k, _, start = init.args
        rows = loop.args[1]
        if start.op != "literal" or start.args != ("0",) or len(rows) < 2:
            continue
        if k in writes(rows[:-1]) or any(x.op == "continue" for x in nodes(rows)):
            continue
        step = rows[-1]
        if (step.op != "assign" or step.args[0].op != "id"
                or step.args[0].args != (k,) or not successor(step.args[1], k)):
            continue
        # A direct statement executes once on every iteration reaching step.
        for row in rows[:-1]:
            if row.op != "do" or id(row.args[0]) not in creates:
                continue
            fields = creates[id(row.args[0])]
            key = fields["key"]
            return key.op == "id" and key.args == (k,) and successor(fields["id"], k)
    return False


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
        t not in simple and not ranged(t) and t != entity + "?" for t in fields.values()
    ):
        return None
    creates = {}
    deletes = False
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
            if head.args[1] == "delete":
                deletes = True
            if head.args[1] == "create":
                if args[0].op != "record":
                    return None
                creates[id(x)] = dict(args[0].args[1])
    if not creates:
        return None

    layout = "Local"
    if not deletes:
        layout = "Index"
        if len(fields) > 2 and dense_keys(body, creates):
            layout = "Dense"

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
                    result = proof(creates[id(x)]["id"])
                    if result is not None:
                        bounds.update(result)
                        del creates[id(x)]
            if s.op in ("let", "var"):
                known[a[0]] = proof(a[2])
            elif s.op == "assign" and a[0].op == "id":
                known[a[0].args[0]] = proof(a[1])

    visit(body)
    return None if creates else Plan(entity, tuple(sorted(bounds)), layout)
