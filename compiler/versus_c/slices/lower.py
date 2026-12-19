"""Stand-only lowering for sums of disjoint projections of one usize variable."""

from dataclasses import dataclass

from nova01 import Compiler, Error, Function

MAX = (1 << 64) - 1


@dataclass(frozen=True)
class Sum:
    name: str
    mask: int
    offset: int
    digits: int

    def add(self, rhs):
        if self.mask & rhs.mask or (self.name and rhs.name and self.name != rhs.name):
            return None
        if self.offset + rhs.offset > MAX:
            return None
        return Sum(
            self.name or rhs.name,
            self.mask | rhs.mask,
            self.offset + rhs.offset,
            self.digits + rhs.digits,
        )


def number(node):
    if node.op == "literal" and node.args[0].isdecimal():
        return int(node.args[0])
    return None


def power(n):
    return n is not None and n > 0 and n & (n - 1) == 0


def binary(node, op):
    return node.op == "binary" and node.args[0] == op


def piece(node, sums):
    if binary(node, "+"):
        return sums.get(id(node))
    n = number(node)
    if n is not None:
        return Sum("", 0, n, 0)
    # x % W, (x / D % W) * D, or (x / D) * D including all high bits.
    scale = None
    if binary(node, "*"):
        _, node, k = node.args
        scale = number(k)
        if not power(scale):
            return None
    mask = MAX
    if binary(node, "%"):
        _, node, k = node.args
        width = number(k)
        if not power(width):
            return None
        mask = width - 1
    elif scale is None:
        return None
    if scale is not None:
        if not binary(node, "/"):
            return None
        _, node, k = node.args
        if number(k) != scale:
            return None
        mask = (mask * scale) & MAX
    if node.op != "id" or not mask:
        return None
    return Sum(node.args[0], mask, 0, 1)


class Arithmetic(Function):
    def __init__(self, *args):
        super().__init__(*args)
        self.sums = {}

    def binary(self, node, want):
        result = super().binary(node, want)
        if result.t != "usize" or not binary(node, "+"):
            return result
        _, a, b = node.args
        left = piece(a, self.sums)
        right = piece(b, self.sums) if left else None
        value = left.add(right) if right else None
        if not value:
            return result
        self.sums[id(node)] = value
        if value.digits < 2:
            return result
        var = self.env.get(value.name)
        if var is None or var.t != "usize":
            return result
        # Both subtrees have already run. Retain all checks and only replace the
        # final successful sum. The grammar has no effectful leaf or second variable.
        prefix = f"size_t {result.c} = "
        if self.lines[-1].startswith(prefix) and " + " in self.lines[-1]:
            masked = f"({var.c} & ((size_t)UINT64_C({value.mask})))"
            self.replace(prefix + masked + f" + ((size_t)UINT64_C({value.offset}));", value)
        return result

    def replace(self, line, value):
        self.lines[-1] = line
        self.comp.joins.append(value)


class Experiment(Compiler):
    worker = Arithmetic

    def __init__(self, text):
        super().__init__(text)
        self.joins = []

    def checked_function(self, k, params, ret, body):
        f = self.worker(self, k, params, ret)
        if not f.block(body, set()) and ret != "void":
            raise Error(self.fns[k][0], "missing return")
        return f
