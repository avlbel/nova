"""Experimental demand masks for ordinary Nova functions. No source generators."""

from demand01 import analysis, log_site
from compiler01 import Compiler
from syntax01 import Node


def is_node(x, op, *args):
    return isinstance(x, Node) and x.op == op and x.args == args


def require(ok, message):
    if not ok:
        raise ValueError(message)


def wrapper(base, name):
    """Only erase an exact forwarding wrapper with an all-true final mask."""
    _, params, ret, body = base.fns[name]
    require(len(body) == 1 and body[0].op == "return", "expected forwarding return")
    call = body[0].args[0]
    require(call and call.op == "call" and call.args[0].op == "id", "expected call")
    head, args = call.args
    target = head.args[0]
    _, actual, result, _ = base.fns[target]
    require(
        len(params) >= 1
        and ret == result == "bool"
        and list(actual.values())[:-1] == list(params.values())
        and len(args) == len(params) + 1,
        "forwarding signature mismatch",
    )
    for (key, typ), arg in zip(params.items(), args):
        if key == next(reversed(params)):
            require(
                typ.startswith("&mut Array<")
                and arg.op == "unary"
                and arg.args[0] == "&mut ",
                "expected output array",
            )
            arg = arg.args[1]
        else:
            require(typ in ("String", "usize", "bool", "i32"), "expected scalar input")
        require(is_node(arg, "id", key), "expected unmodified argument")
    record = list(params.values())[-1][len("&mut Array<") : -1]
    require(record in base.records and args[-1].op == "record", "expected record mask")
    mask, bits = args[-1].args
    require(
        base.records[mask] == dict.fromkeys(base.records[record], "bool")
        and all(is_node(bit, "literal", "true") for _, bit in bits),
        "mask must enable every field by name",
    )
    return record, target, mask


def total(expr, scalars):
    """Total usize expressions, independent of all gated values."""
    if expr.op == "literal":
        return expr.args[0].isdecimal()
    if expr.op == "id":
        return expr.args[0] in scalars
    if expr.op == "binary":
        op, lhs, rhs = expr.args
        return (
            op in ("/", "%")
            and rhs.op == "literal"
            and rhs.args[0].isdecimal()
            and int(rhs.args[0]) > 0
            and total(lhs, scalars)
        )
    return False


def check_projection(base, record, target):
    """Sufficient condition for independent fields and identical effects.

    Accept exactly: zero locals, per-field gates, one append and return true.
    No reads of the destination or conditional errors, loops or calls.
    """
    _, params, _, body = base.fns[target]
    *inputs, out, mask = params
    fields = base.records[record]
    n = len(fields)
    require(
        set(fields.values()) == {"usize"} and len(body) == 2 * n + 2,
        "expected one gated usize per field",
    )
    scalars = {k for k in inputs if params[k] == "usize"}
    zeros = set()
    for stmt in body[:n]:
        require(
            stmt.op == "var"
            and stmt.args[1] == "usize"
            and is_node(stmt.args[2], "literal", "0"),
            "expected zero initializer",
        )
        zeros.add(stmt.args[0])
    gates = {}
    for stmt in body[n:-2]:
        require(stmt.op == "if", "expected field gate")
        cond, yes, no = stmt.args
        require(
            cond.op == "field"
            and is_node(cond.args[0], "id", mask)
            and len(yes) == 1
            and yes[0].op == "assign"
            and not no,
            "invalid field gate",
        )
        lhs, rhs = yes[0].args
        require(
            lhs.op == "id" and lhs.args[0] in zeros and total(rhs, scalars),
            "expected independent total expression",
        )
        gates[cond.args[1]] = lhs.args[0]
    require(
        set(gates) == fields.keys() and set(gates.values()) == zeros,
        "gates must cover each field once",
    )
    push, ret = body[-2:]
    require(
        ret.op == "return"
        and is_node(ret.args[0], "literal", "true")
        and push.op == "do",
        "expected append and unconditional success",
    )
    head, args = push.args[0].args
    require(
        head.op == "field"
        and head.args[1] == "push"
        and is_node(head.args[0], "id", out)
        and len(args) == 1
        and args[0].op == "record"
        and args[0].args[0] == record
        and all(is_node(v, "id", gates[k]) for k, v in args[0].args[1]),
        "output must preserve field identity",
    )


def specialize_native(source, readers, *, trusted=(), **options):
    """Pass constant masks at analyzed calls. Trust requires an explicit name."""
    base = Compiler(source, **options)
    base.build(library=True)
    links = {k: wrapper(base, k) for k in readers}
    trusted = frozenset(trusted)
    require(trusted <= links.keys(), "unknown trusted reader")
    records = {}
    for key, (record, target, _) in links.items():
        records[key] = record
        if key not in trusted:
            check_projection(base, record, target)
    trace = {"graphs": {}, "sites": [], "trusted": sorted(trusted)}
    changes = {}
    for name, head, key, wanted, fields in analysis(base, records, trace):
        _, target, mask = links[key]
        if wanted == fields.keys():
            target = key
        else:
            changes[head.pos] = key, target, mask, wanted
        log_site(trace, name, head, key, wanted, target)
    if not changes:
        return base, trace

    final = Compiler(source, **options)

    def visit(x):
        if isinstance(x, Node):
            if x.op == "call" and x.args[0].op == "id" and x.args[0].pos in changes:
                head, args = x.args
                key, target, mask, wanted = changes.pop(head.pos)
                require(head.args == (key,), "unexpected call site")
                bits = [
                    (
                        k,
                        Node(
                            head.pos, "literal", ("true" if k in wanted else "false",)
                        ),
                    )
                    for k in final.records[mask]
                ]
                head.args = (target,)
                args.append(Node(head.pos, "record", (mask, bits)))
            visit(x.args)
        elif isinstance(x, (list, tuple)):
            for arg in x:
                visit(arg)

    for fn in final.fns.values():
        visit(fn[3])
    require(not changes, "unresolved mask site")
    final.build(library=True)
    return final, trace
