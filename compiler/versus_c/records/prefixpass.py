"""Specialize supplied rows, retain the original projections on all other rows."""

from impact.why.explain import model
from intervals01 import MAX, arithmetic
from nova01 import unique
from ranges01 import Unknown
from versus_c.call_range.width import MAX32
from versus_c.pipeline.join import recognize, indexed
from versus_c.records.fieldpass import Carry


def total_word(fn):
    """Prove termination without a failing operation at either supported width."""
    if list(fn[1].values()) != ["usize"]:
        return False
    try:
        tree = model(fn, MAX32)
    except ValueError:
        return False
    if tree is None:
        return False
    for limit in (MAX32, MAX):
        values = {}
        for node in tree[2]:
            if node.op == "literal":
                result = (int(node.args[0]),) * 2
            elif node.op == "id":
                result = (0, limit)
            else:
                op, lhs, rhs = node.args
                a, b = values[id(lhs)], values[id(rhs)]
                if op not in ("+", "-", "*", "/", "%") or (
                    op in ("/", "%") and b[0] == 0
                ):
                    return False
                result = arithmetic(op, a, b, ordered=False)
            if not 0 <= result[0] <= result[1] <= limit:
                return False
            values[id(node)] = result
    return True


class Prefix(Carry):
    def suffix_view(self, original, first, second):
        lo, hi = original.statement_lines[id(second)]
        return original.lines[lo:hi]

    def join(self, f, k, params, body, fallback=None):
        def normal():
            return super(Prefix, self).join(f, k, params, body, fallback)

        # Only Once passes a separate original after proving and narrowing
        # both calls. The multi-counter/multi-field case stays unchanged.
        if fallback is None or not self.include_supply:
            return normal()
        try:
            count, first, second, store, total = recognize(f, body)
            records = indexed(store.args[0], body[0].args[0])
        except Unknown:
            return normal()
        if not total or not all(
            total_word(self.fns[row.args[1].args[0].args[0]]) for row in (first, second)
        ):
            return normal()

        tests = [f"v_{count}->len <= v_{records}->len"]
        for key, typ in params.items():
            if key not in (count, records):
                if unique(typ):
                    tests.append(f"v_{key}->len == v_{records}->len")
                else:
                    tests.append(f"v_{key}->len >= v_{count}->len")
        guard = " && ".join(tests)

        fast = self.schedule(f, fallback, body, first, second, store)
        old = fallback.lines
        begin = fallback.statement_lines[id(body[1])][0]
        finish = fallback.statement_lines[id(body[5])][1]
        f.lines = (
            old[:begin]
            + [f"if ({guard}) {{"]
            + fast
            + ["} else {"]
            + old[begin:finish]
            + ["}"]
            + old[finish:]
        )
        self.plans[k] = dict(passes=1, guard=guard, total=True, suffix=True)
        return f

    def schedule(self, f, fallback, body, first, second, store):
        # Once substitutes one list entry per call without changing spans.
        def span(row):
            return f.statement_lines[id(row)]

        def block(row):
            start, end = span(row)
            return f.lines[start:end]

        begin, stop = span(body[1])
        cut = span(store)[1]
        prefix = (
            f.lines[begin:cut]
            + block(first)
            + self.second_view(f, first, second, block)
            + f.lines[cut:stop]
        )
        # Do not reset the induction variable here. Resume the original
        # first projection loop at the supplier's end, insert the second
        # write before its increment. No field bound applies in this loop.
        start, end = span(body[3])
        after = span(first)[1]
        old = fallback.lines
        suffix = old[start:after] + self.suffix_view(fallback, first, second) + old[after:end]
        return prefix + suffix


class Forward(Prefix):
    def suffix_view(self, original, first, second):
        def block(row):
            a, b = original.statement_lines[id(row)]
            return original.lines[a:b]

        # All three arguments refer to the unmodified wide projections.
        return self.second_view(original, first, second, block)
