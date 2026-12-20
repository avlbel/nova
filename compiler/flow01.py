"""Experimental forwarding by iteration and uses, independent of the consumer's formula."""

from dataclasses import dataclass
from itertools import pairwise

from lookup01 import Pipeline, literal_var

EXPRESSIONS = frozenset(
    {"literal", "id", "index", "binary", "field", "call", "record", "unary"}
)
PRODUCER = EXPRESSIONS | {"let", "do", "if"}
CONSUMER = EXPRESSIONS | {"let", "var", "assign", "if"}


class Keep(Exception):
    """No proof. Leave this pair in its original order."""


def require(ok, reason):
    if not ok:
        raise Keep(reason)


def rows(ir, region):
    return [ir.ops[k] for k in ir.regions[region]]


@dataclass
class Loop:
    counter: int
    extent: str
    array: int | None
    body: list


def loop(ir, v, reset=None):
    (test,) = ir.inputs(v)
    require(test.op == "binary" and test.tag in ("<", ">"), "condition")
    index, limit = ir.inputs(test)
    if test.tag == ">":
        index, limit = limit, index
    require(index.op == "id", "counter")
    i = index.root
    start = ir.ops[i]
    require(
        literal_var(ir, start)
        and start.scope == v.scope
        and int(ir.ops[start.inputs[0]].tag) == 0,
        "counter start",
    )
    if reset is None:
        require(ir.uses[i][0] == index.id, "earlier counter use")
    else:
        require(reset.root == i, "reset target")
    array = None
    if test.less_than_len:
        _, array = test.less_than_len
        extent = f"v_{ir.ops[array].tag}->len"
    elif limit.op == "literal":
        extent = f"((size_t)UINT64_C({int(limit.tag)}))"
    else:
        require(
            limit.op == "id"
            and ir.ops[limit.root].op == "param"
            and ir.ops[limit.root].type == "usize",
            "mutable limit",
        )
        extent = f"v_{limit.tag}"
    body = rows(ir, v.regions[0])
    require(len(body) >= 2 and body[-1].op == "assign" and body[-1].root == i, "step")
    step, dst = ir.inputs(body[-1])
    require(dst.op == "id" and step.op == "binary" and step.tag == "+", "step")
    a, b = ir.inputs(step)
    if a.op == "literal":
        a, b = b, a
    require(
        a.op == "id" and a.root == i and b.op == "literal" and int(b.tag) == 1, "stride"
    )
    return Loop(i, extent, array, body)


def tree(ir, v):
    yield v
    for child in ir.inputs(v):
        yield from tree(ir, child)
    for region in v.regions:
        for row in rows(ir, region):
            yield from tree(ir, row)


def preflight(ir, expr, first, guards):
    """Bound a sum of invariant usize values and induction variables at the last iteration.
    Child checks precede parent sums. The emitted C uses short circuit evaluation.
    """
    if expr.op == "literal":
        return f"((size_t)UINT64_C({int(expr.tag)}))"
    if expr.op == "id":
        binding = ir.ops[expr.root]
        require(binding.type == "usize", "upper bound")
        if expr.root == first.counter:
            return f"({first.extent}-1)"
        require(binding.scope != first.body[0].scope, "iteration local")
        return f"v_{binding.tag}"
    require(expr.op == "binary" and expr.tag == "+", "unbounded producer")
    a, b = [preflight(ir, x, first, guards) for x in ir.inputs(expr)]
    guards.append(f"{a} <= SIZE_MAX - {b}")
    return f"({a}+{b})"


def producer(ir, first, push):
    """Prove that producing all items first cannot fail on the guarded path."""
    guards = []
    producer_reads = set()
    for row in first.body[:-1]:
        for op in tree(ir, row):
            if op is push or op.id == push.inputs[0]:
                continue
            require(op.op in PRODUCER, "unsupported operation")
            require(
                not op.type.startswith("&")
                and not op.may_diverge
                and (op.op != "call" or op.total_call),
                "producer call or borrow",
            )
            if op.op == "id":
                var = ir.ops[op.root]
                if var.type.startswith("&"):
                    require(
                        var.op == "param" and var.type.startswith("&Array<"),
                        "input alias",
                    )
                producer_reads.add(op.root)
            if op.risks:
                require(
                    op.risks == ("overflow",) and op.type == "usize", "producer trap"
                )
                preflight(ir, op, first, guards)
    if first.array is not None:
        producer_reads.add(first.array)

    return producer_reads, tuple(dict.fromkeys(guards))


def consumer(ir, second, i, buf, producer_reads, by_len):
    """Check all uses and loop-carried dependencies, regardless of the computation."""
    j = second.counter
    loads = []
    for row in second.body[:-1]:
        for op in tree(ir, row):
            require(op.op in CONSUMER, "unsupported operation")
            require(
                not op.type.startswith("&") and (op.op != "call" or op.total_call),
                "consumer call or borrow",
            )
            if op.op == "id":
                require(i == j or op.root != i, "final producer counter")
                var = ir.ops[op.root]
                if var.type.startswith("&"):
                    require(
                        var.op == "param" and "Array<" in var.type, "consumer alias"
                    )
            if op.op == "assign":
                _, dest = ir.inputs(op)
                require(
                    op.root not in producer_reads | {i, j, buf.id}, "loop dependence"
                )
                target = ir.ops[op.root]
                if dest.op == "index":
                    require(
                        target.op == "param"
                        and target.type in ("&mut Array<usize>", "&mut Array<i32>"),
                        "output ownership",
                    )
                    require(
                        all(
                            ir.ops[k].type != target.type.replace("&mut ", "&")
                            for k in producer_reads
                        ),
                        "possible input alias",
                    )
                else:
                    require(
                        dest.op == "id" and target.type in ("usize", "bool", "i32"),
                        "indirect write",
                    )
            if op.root == buf.id:
                require(op.op in ("id", "index"), "indirect element access")
            if op.op == "index" and op.root == buf.id:
                base, idx = ir.inputs(op)
                require(
                    base.op == "id" and idx.op == "id" and idx.root == j,
                    "nonlocal index",
                )
                loads.append(op)
    require(
        loads and len(ir.uses[buf.id]) == 1 + int(by_len) + len(loads),
        "other buffer use",
    )
    return loads


def analyze(ir, a, b, middle):
    first = loop(ir, a)
    resets = [r for r in middle if not literal_var(ir, r)]
    require(len(resets) <= 1, "intervening code")
    reset = resets[0] if resets else None
    if reset:
        require(
            reset.op == "assign" and reset.root == first.counter, "intervening effect"
        )
        value, dst = ir.inputs(reset)
        require(
            dst.op == "id" and value.op == "literal" and int(value.tag) == 0, "reset"
        )
    second = loop(ir, b, reset)
    if first.array is not None:
        src = ir.ops[first.array]
        require(src.op == "param" and src.type.startswith("&Array<"), "mutable input")
    action = first.body[-2]
    filtered = action.op == "if"
    if filtered:
        yes, no = action.regions
        require(
            not ir.regions[no] and len(ir.regions[yes]) == 1 and not reset,
            "filter shape",
        )
        action = rows(ir, yes)[0]
    require(
        action.op == "do" and all(x.op == "let" for x in first.body[:-2]),
        "producer shape",
    )
    (push,) = ir.inputs(action)
    require(push.op == "method" and push.tag == "push", "producer write")
    receiver, value = ir.inputs(push)
    require(receiver.op == "id", "indirect buffer")
    buf = ir.ops[receiver.root]
    require(
        buf.scope == a.scope
        and buf.op == "var"
        and ir.ops[buf.inputs[0]].op == "init"
        and buf.type.startswith("Array<")
        and buf.type != "Array<String>",
        "buffer ownership",
    )
    by_len = second.array == buf.id
    require(
        by_len or (not filtered and first.extent == second.extent), "unequal domains"
    )

    producer_reads, guards = producer(ir, first, push)
    loads = consumer(ir, second, first.counter, buf, producer_reads, by_len)
    return Pipeline(
        first.extent,
        buf,
        first.body,
        second.body,
        value,
        loads,
        action,
        filtered,
        reset,
        guards,
    )


def plan(ir):
    ir.flow = []
    for region in ir.regions:
        block = [ir.ops[k] for k in region]
        for x, y in pairwise(k for k, v in enumerate(block) if v.op == "while"):
            a, b = block[x], block[y]
            entry = {"loops": [a.site, b.site]}
            ir.flow.append(entry)
            try:
                result = analyze(ir, a, b, block[x + 1 : y])
            except Keep as e:
                entry["keep"] = str(e)
                continue
            entry.update(
                forward=result.buffer.tag,
                reads=len(result.reads),
                filtered=result.filtered,
                guards=list(result.guards),
            )
            return a, b, result
    return None


def conditional_counts(ir, pair):
    """Prove unit increments bounded by a complete consumer traversal.

    The checked pair excludes early jumps, inner loops, extra induction
    updates and non-literal declarations between loops. The proof applies
    equally to the original consumer and to a forwarded consumer.
    """
    if not pair:
        return
    first, second, p = pair
    if first.scope != 0 or p.filtered or p.reset:
        return
    (test,) = ir.inputs(second)
    j = p.consumer[-1].root
    if test.less_than_len != (j, p.buffer.id):
        return

    # Reject aliases and opaque effects. Count writes recursively, including
    # alternate branches, and identify bindings by ID rather than spelling.
    writes = {}
    for op in tree(ir, second):
        if "*" in op.writes or op.op in ("unary", "call"):
            return
        for binding in op.writes:
            writes.setdefault(binding, []).append(op.id)

    for branch in p.consumer:
        if branch.op != "if":
            continue
        yes, no = (rows(ir, i) for i in branch.regions)
        if no or len(yes) != 1 or yes[0].op != "assign":
            continue
        write = yes[0]
        add, dest = ir.inputs(write)
        if dest.op != "id" or add.op != "binary" or add.tag != "+":
            continue
        counter = ir.ops[dest.root]
        if not (
            first.id < counter.id < second.id
            and counter.scope == first.scope
            and literal_var(ir, counter)
            and int(ir.inputs(counter)[0].tag) == 0
            and writes.get(counter.id) == [write.id]
        ):
            continue
        value, one = ir.inputs(add)
        if not (
            value.op == "id" and value.root == counter.id
            and one.op == "literal" and int(one.tag) == 1
        ):
            continue
        # Initially both are zero. At most one increment occurs before
        # each unconditional step of j, so count <= j < len <= SIZE_MAX.
        if add.risks == ("overflow",):
            yield add, test
