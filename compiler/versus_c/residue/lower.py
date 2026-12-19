"""An opt-in experiment using the ordinary typed emitter and its interval facts."""

from dataclasses import dataclass

from nova01 import Compiler, Error, Function


@dataclass(frozen=True)
class Cut:
    low: int
    high: int

    def emit(self, value, style=True):
        low, high = f"UINT64_C({self.low})", f"UINT64_C({self.high})"
        if style == "shift":
            d = self.high - self.low
            k = (d - 1).bit_length()
            bias = (1 << k) - d
            # 0 <= r < 2*d. The biased value crosses 2**k exactly at d.
            r = f"((uint64_t)({value}) - {low})"
            return f"{r} - (({r} + UINT64_C({bias})) >> {k}) * UINT64_C({d})"
        if style == "offset":
            return f"{value} - ({value} >= {high} ? {high} : {low})"
        if style == "flag":
            return (
                f"{value} - {low} - (size_t)({value} >= {high}) * UINT64_C({self.high - self.low})"
            )

        # Both subtractions are non-negative on the path taking that arm.
        return (
            f"{value} >= UINT64_C({self.high}) ? "
            f"{value} - UINT64_C({self.high}) : {value} - UINT64_C({self.low})"
        )


def decision(bounds, divisor):
    lo, hi = bounds
    if divisor <= 0:
        return None, "nonpositive"
    if divisor & (divisor - 1) == 0:
        return None, "power_of_two"
    if not 0 <= lo <= hi < 2**32:
        return None, "outside_u32"
    a, b = lo // divisor, hi // divisor
    if a == b:
        return None, "single_quotient"
    if b != a + 1:
        return None, "multiple_boundaries"
    return Cut(a * divisor, b * divisor), "adjacent_quotients"


def cut(bounds, divisor):
    return decision(bounds, divisor)[0]


def literal(node):
    if node.op == "literal" and node.args[0].isdecimal():
        return int(node.args[0])
    return 0


class Arithmetic(Function):
    def __init__(self, *args):
        super().__init__(*args)
        self.operands = {}
        self.guards = {}

    def value(self, node, *args, **kwargs):
        result = super().value(node, *args, **kwargs)
        self.operands[id(node)] = result.c
        return result

    def binary(self, node, want):
        result = super().binary(node, want)
        if result.t != "usize":
            return result
        op, left, right = node.args
        if op == "%" and self.comp.select:
            plan = cut(self.intervals[id(left)], literal(right))
            if plan:
                a = self.operands[id(left)]
                b = self.operands[id(right)]
                # The ordinary backend has already materialized the operands.
                # Refuse to edit anything except the exact final assignment.
                if self.lines[-1] == f"size_t {result.c} = {a} % {b};":
                    self.lines[-1] = f"size_t {result.c} = {plan.emit(a, self.comp.select)};"
                    self.comp.cuts.append((node.pos, plan))
        if self.comp.affine and op in ("*", "+"):
            index = len(self.lines) - 2
            if self.arithmetic_sites.get(index) == id(node):
                self.guards[id(node)] = index
                if op == "+":
                    self.combine(node, left, right, index)
        return result

    def combine(self, node, left, right, add):
        mul = self.guards.get(id(left))
        if mul is None or mul + 3 != add or left.op != "binary" or left.args[0] != "*":
            return
        _, x, scale = left.args
        if left.pos != node.pos or not literal(scale) or not literal(right):
            return
        v, a, b = (self.operands[id(t)] for t in (x, scale, right))
        # The intervening statements are a pure multiply and a literal assertion.
        # Both overflow sites have identical diagnostics and no observable gap.
        product = f"size_t {self.operands[id(left)]} = {v} * {a};"
        if self.lines[mul + 1] != product or not self.lines[mul + 2].startswith("_Static_assert("):
            return
        if self.comp.affine == "combine":
            self.lines[mul] = f'check({v}<=(SIZE_MAX-{b})/{a},"overflow","{node.pos}");'
        else:
            # Only for a diagnostic lower bound on already validated benchmark inputs.
            self.lines[mul] = ""
        self.lines[add] = ""
        self.comp.pairs.append(node.pos)


class Experiment(Compiler):
    worker = Arithmetic

    def __init__(self, text, *, select=False, affine=None):
        super().__init__(text)
        if select not in (False, True, "offset", "flag", "shift"):
            raise ValueError(select)
        if affine not in (None, "combine", "diagnostic"):
            raise ValueError(affine)
        self.select = select
        self.affine = affine
        self.cuts = []
        self.pairs = []

    def checked_function(self, k, params, ret, body):
        f = self.worker(self, k, params, ret)
        if not f.block(body, set()) and ret != "void":
            raise Error(self.fns[k][0], "missing return")
        return f
