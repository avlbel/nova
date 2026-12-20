"""Spend a bounded analysis budget only at an existing ranged write."""

from collections import Counter
from dataclasses import dataclass

from intervals01 import arithmetic, bounds, ranged, stable
from nova01 import Error
from versus_c.call_range.width import fits, InlineFunction, NarrowCompiler


@dataclass(frozen=True)
class Certificate:
    owner: str
    write: str
    target: str
    pivot: str
    cases: int
    before: tuple
    after: tuple


def partition(root, intervals, env):
    """Condition a short usize tree on one immutable binding. Fail closed."""
    nodes, pending = [], [root]
    uses, known = Counter(), {}
    while pending:
        node = pending.pop()
        if len(nodes) == 31 or id(node) not in intervals:
            return
        nodes.append(node)
        if node.op == "binary" and node.args[0] in ("+", "-", "*", "/", "%"):
            pending.extend(node.args[1:])
        elif node.op == "id" and stable(node, env):
            name = node.args[0]
            uses[name] += 1
            if known.setdefault(name, intervals[id(node)]) != intervals[id(node)]:
                return
        elif node.op != "literal":
            return

    candidates = [
        (hi - lo, k)
        for k, (lo, hi) in known.items()
        if uses[k] > 1 and fits((lo, hi)) and 0 < hi - lo < 32
    ]
    if not candidates:
        return
    width, pivot = min(candidates)
    results = []
    start = known[pivot][0]
    for n in range(start, start + width + 1):
        limits = {}
        for node in reversed(nodes):
            if node.op == "binary":
                op, left, right = node.args
                a, b = limits[id(left)], limits[id(right)]
                if op in ("/", "%") and b[0] == 0:
                    return
                current = arithmetic(op, a, b, ordered=False)
            elif node.op == "id" and node.args[0] == pivot:
                current = (n, n)
            else:
                current = intervals[id(node)]
            if not fits(current):
                return
            limits[id(node)] = current
        results.append(limits[id(root)])
    hull = min(a for a, _ in results), max(b for _, b in results)
    return pivot, len(results), intervals[id(root)], hull


class SplitFunction(InlineFunction):
    def __init__(self, *args):
        self.definitions = {}
        self.write = None
        super().__init__(*args)

    def block(self, body, after):
        # The normal checker rejects use before definition and shadowing.
        # Do not let a local escape into another branch with the same spelling.
        previous = self.definitions
        self.definitions = previous.copy()
        for row in body:
            if row.op == "let" and row.args[2].op == "binary":
                self.definitions[row.args[0]] = row.args[2]
        try:
            return super().block(body, after)
        finally:
            self.definitions = previous

    def value(self, x, want=None, *, checked_by_callee=False):
        if x.op != "id" or not ranged(want) or not stable(x, self.env):
            return super().value(x, want, checked_by_callee=checked_by_callee)
        self.write = (self.definitions.get(x.args[0]), want, x.pos)
        try:
            return super().value(x, want, checked_by_callee=checked_by_callee)
        finally:
            self.write = None

    def guard(self, cond, msg, p):
        # Keep the normal facts, type errors, trap summary and statement indices.
        super().guard(cond, msg, p)
        if self.write is None:
            return
        expr, target, pos = self.write
        if expr is None or pos != p or msg != "range " + target:
            return
        result = partition(expr, self.intervals, self.env)
        if result:
            lo, hi = bounds(target)
            a, b = result[-1]
            if lo <= a <= b <= hi:
                self.comp.proofs.append(Certificate(self.owner_name, p, target, *result))
                self.lines[-1] = ""


class SplitCompiler(NarrowCompiler):
    function = SplitFunction

    def __init__(self, text):
        super().__init__(text)
        self.proofs = []

    def checked_function(self, k, params, ret, body):
        f = self.function(self, k, params, ret)
        if not f.block(body, set()) and ret != "void":
            raise Error(self.fns[k][0], "missing return")
        return f
