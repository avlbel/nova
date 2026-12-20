"""Recognize checked counted loops and reorder only independently total writes."""

from ranges01 import Unknown, binary, increment, name, need, number
from versus_c.pipeline.partition import SplitFunction
from versus_c.pipeline.proofs import ForceSplit


def indexed(node, index):
    need(node.op == "index" and name(node.args[1]) == index)
    return name(node.args[0])


def counted(loop, index):
    need(loop.op == "while")
    cond, statements, other = loop.args
    need(not other and len(statements) >= 2)
    lhs, rhs = binary(cond, "<")
    need(name(lhs) == index and rhs.op == "field" and rhs.args[1] == "len")
    increment(statements[-1], index)
    return name(rhs.args[0]), statements[:-1]


def projection(f, start, loop, index, records, require_calls):
    need(start.op == "assign" and name(start.args[0]) == index and number(start.args[1]) == 0)
    owner, body = counted(loop, index)
    need(owner == records and len(body) == 1 and body[0].op == "assign")
    dst, expr = body[0].args
    output = indexed(dst, index)
    need(f.params.get(output) == "&mut Array<usize>" and expr.op == "call")
    fn, args = expr.args
    need(len(args) == 1 and args[0].op == "field")
    need(indexed(args[0].args[0], index) == records)
    # A successful inlining means a pure return expression with all
    # intermediates, including divisions, proved safe for this exact use.
    key = f.owner_name, expr.pos, name(fn), args[0].pos
    if require_calls:
        need(any((u.owner, u.call, u.target, u.argument) == key for u, _ in f.comp.inlined))
    return output, body[0]


def pure(node, index, params, locals_):
    if node.op == "binary":
        op, left, right = node.args
        need(op in ("+", "-", "*", "/", "%", "<", "<=", ">", ">=", "==", "!=", "||", "&&"))
        pure(left, index, params, locals_)
        pure(right, index, params, locals_)
    elif node.op == "index":
        need(params.get(indexed(node, index)) == "&Array<usize>")
    elif node.op == "literal":
        number(node)
    else:
        need(name(node) in locals_)


def recognize(f, body, *, require_calls=True):
    need(f.result == "usize" and len(body) == 7)
    init, supply, reset, left, again, right, ret = body
    need(init.op == "var")
    index, typ, zero = init.args
    need(typ == "usize" and number(zero) == 0)
    need(ret.op == "return" and name(ret.args[0]) == index)
    count, statements = counted(supply, index)
    need(f.params.get(count) == "&Array<usize>")
    store = statements[-1]
    need(store.op == "assign")
    records = indexed(store.args[0], index)
    record = store.args[1]
    need(record.op == "record")
    tag, fields = record.args
    need(f.params.get(records) == f"&mut Array<{tag}>" and len(fields) == 1)
    a, first = projection(f, reset, left, index, records, require_calls)
    b, second = projection(f, again, right, index, records, require_calls)
    need(len({records, a, b}) == 3)
    need(all(t == "&Array<usize>" or k in (records, a, b) for k, t in f.params.items()))

    # All array reads in the producer are indexed by the same counter.
    # An early return or any remaining check requires completing that
    # whole pass before the first consumer writes a single word.
    names = set()
    early = False
    for row in statements[:-1]:
        if row.op == "let":
            k, _, expr = row.args
            need(id(expr) in f.intervals)  # Only usize. i32 narrowing can trap without guard().
            pure(expr, index, f.params, names)
            names.add(k)
        else:
            need(row.op == "if")
            test, yes, no = row.args
            need(not no and len(yes) == 1 and yes[0].op == "return")
            need(name(yes[0].args[0]) == index)
            pure(test, index, f.params, names)
            early = True
    pure(fields[0][1], index, f.params, names)
    start = f.statement_lines[id(supply)][0]
    end = f.statement_lines[id(store)][1]
    checks = any(start <= i < end for i in f.checks)
    return count, first, second, store, not (early or checks)


class JoinFunction(SplitFunction):
    track_statements = True

    def __init__(self, *args):
        self.checks = []
        super().__init__(*args)

    def guard(self, *args):
        super().guard(*args)
        if self.lines[-1]:
            self.checks.append(len(self.lines) - 1)


class Joined(ForceSplit):
    function = JoinFunction
    include_supply = True

    def __init__(self, text):
        super().__init__(text)
        self.plans = {}

    def second_view(self, f, first, second, block):
        return block(second)

    def checked_function(self, k, params, ret, body):
        f = super().checked_function(k, params, ret, body)
        return self.join(f, k, params, body)

    def join(self, f, k, params, body, fallback=None):
        try:
            count, first, second, store, total = recognize(f, body)
        except Unknown:
            return f
        one = self.include_supply and total
        lines = f.lines

        def span(row):
            return f.statement_lines[id(row)]

        def block(row):
            start, end = span(row)
            return lines[start:end]

        # Leave the declaration and final return outside both branches.
        # The induction variable is still in scope, and ends at the same n.
        begin = span(body[1 if one else 2])[0]
        end = span(body[5])[1]
        cut = span(store if one else first)[1]
        stop = span(body[1 if one else 3])[1]
        insert = (block(first) if one else []) + self.second_view(f, first, second, block)
        fast = lines[begin:cut] + insert + lines[cut:stop]
        guard = " && ".join(f"v_{x}->len == v_{count}->len" for x in params if x != count)
        slow = lines[begin:end]
        if fallback is not None:
            # Only the combined producer/consumer path has the extra fact.
            # Replay all original loops, including any full-width calls.
            if not one:
                return fallback
            spans = fallback.statement_lines
            slow = fallback.lines[spans[id(body[1])][0] : spans[id(body[5])][1]]
        f.lines = (
            lines[:begin] + [f"if ({guard}) {{"] + fast + ["} else {"] + slow + ["}"] + lines[end:]
        )
        self.plans[k] = dict(passes=1 if one else 2, guard=guard, total=total)
        return f


class Two(Joined):
    include_supply = False
