"""Checked loop specialization for private buffers and immutable UTF-8 reads.

Bounds refer only to immutable function arguments. A successful entry guard
makes the reservation and each marked arithmetic operation safe. Subscripts
keep their original checks. Unsupported control flow abandons the proof.
"""

from dataclasses import dataclass
from compact01 import nodes
from ranges01 import LIMIT, MAX, Unknown, binary, method, name, need, number


@dataclass(frozen=True)
class Bound:
    high: int
    code: str

    def combine(self, op, other):
        high = self.high + other.high if op == "+" else self.high * other.high
        need(high <= MAX)
        if self.code.isdecimal() and other.code.isdecimal():
            return constant(high)
        if op == "*" and self.high == 1 and self.code == "1":
            return other
        # The guards check scalar limits before these expressions run.
        need(len(self.code) + len(other.code) < 512)
        return Bound(high, f"({self.code} {op} {other.code})")


def constant(n):
    need(0 <= n <= MAX)
    return Bound(n, str(n) if n < 2**31 else f"UINT64_C({n})")


class Batch:
    def __init__(self, params):
        self.params = params
        self.strings = {k for k, t in params.items() if t == "String"}
        self.guards = ["SIZE_MAX == UINT64_MAX"] + [
            f"{self.input_size(k)} <= {LIMIT}" for k in params
        ]
        self.init = {}
        self.scope = {}
        self.arrays = set()
        self.push = {}
        self.reset = {}
        self.loops = {}
        self.steps = {}
        self.assign = {}
        self.cache = {}
        self.expressions = {}
        self.visiting = set()
        self.safe = set()
        self.reserve = {}

    def input_size(self, k):
        return f"v_{k}.len" if k in self.strings else f"v_{k}"

    def byte_read(self, x):
        head, args = x.args
        need(head.op == "field" and head.args[1] == "byte" and len(args) == 1)
        need(name(head.args[0]) in self.strings)
        # A successful checked read is an unsigned byte, regardless of index.
        return constant(255)

    def scan(self, rows, path=()):
        for row in rows:
            a = row.args
            if row.op in ("let", "var"):
                k, _, rhs = a
                need(k not in self.scope and k not in self.params)
                self.scope[k] = path
                if rhs.op == "init":
                    need(rhs.args == ("Array<usize>",))
                    self.arrays.add(k)
                else:
                    self.init[k] = rhs
            elif row.op == "assign":
                k = name(a[0])
                if id(row) not in self.steps:
                    # An accumulator has exactly one syntactic update.
                    need(k not in self.assign)
                    self.assign[k] = (a[1], path)
            elif row.op == "while":
                cond, body, _ = a
                need(cond.op == "binary" and body)
                op, counter, end = cond.args
                need(op in ("<", ">"))
                k = name(counter)
                up = op == "<"
                step = body[-1] if up else body[0]
                need(step.op == "assign" and name(step.args[0]) == k)
                left, one = binary(step.args[1], "+" if up else "-")
                need(name(left) == k and number(one) == 1)
                # No other update, even in a nested loop or a branch.
                for s in nodes(body):
                    if s.op == "assign" and s is not step:
                        need(name(s.args[0]) != k)
                self.steps[id(step)] = (k, up, end)
                if not up:
                    self.safe.add(id(step.args[1]))  # k > end >= 0
                self.loops[id(row)] = (k, up, end)
                self.scan(body, path + (id(row),))
            elif row.op == "if":
                self.scan(a[1], path)
                self.scan(a[2], path)
            elif row.op == "do":
                if a[0].args[0].op == "field" and a[0].args[0].args[1] == "truncate":
                    k, arg = method(row, "truncate")
                    need(k in self.arrays and number(arg) == 0 and k not in self.reset)
                    self.reset[k] = row
                else:
                    k, arg = method(row, "push")
                    need(k in self.arrays and k not in self.push)
                    self.push[k] = (arg, path)
            else:
                need(row.op == "return")

    def count(self, k, path):
        result = constant(1)
        for loop in path[len(self.scope[k]) :]:
            i, up, end = self.loops[loop]
            trips = self.upper(end) if up else self.bound(i)
            result = result.combine("*", trips)
        return result

    def bound(self, k):
        if k in self.params:
            return Bound(LIMIT, "v_" + k)
        if k in self.cache:
            return self.cache[k]
        need(k not in self.visiting)
        self.visiting.add(k)
        if k in self.arrays:
            result = self.count(k, self.push[k][1])
        else:
            result = self.upper(self.init[k])
            # A counter is at most max(initial, upper limits) at any point.
            for counter, up, end in self.steps.values():
                if counter == k:
                    need(k not in self.assign)
                    if up:
                        result = constant(max(result.high, self.upper(end).high))
            if k in self.assign:
                x, path = self.assign[k]
                if (
                    x.op == "binary"
                    and x.args[0] == "+"
                    and x.args[1].op == "id"
                    and name(x.args[1]) == k
                ):
                    term = x.args[2]
                    need(k not in term.names())
                    delta = self.count(k, path).combine("*", self.upper(term))
                    result = result.combine("+", delta)
                else:
                    # Includes modular recurrences. The inner expression must
                    # still prove every operation independently below.
                    result = constant(max(result.high, self.upper(x).high))
        self.visiting.remove(k)
        self.cache[k] = result
        return result

    def upper(self, x):
        key = id(x)
        if key not in self.expressions:
            # Memoize shared bounds and reject cycles through an array read.
            self.expressions[key] = None
            self.expressions[key] = self.expression(x)
        result = self.expressions[key]
        need(result is not None)
        return result

    def expression(self, x):
        a = x.args
        if x.op == "literal":
            return constant(number(x))
        if x.op == "id":
            return self.bound(name(x))
        if x.op == "field":
            # UTF-8 byte length bounds both the byte and scalar counts.
            k = name(a[0])
            need(a[1] == "len" or (a[1] == "byte_len" and k in self.strings))
            return self.bound(k)
        if x.op == "call":
            return self.byte_read(x)
        if x.op == "index":
            return self.upper(self.push[name(a[0])][0])
        need(x.op == "binary")
        op, l, r = a
        if op == "%":
            return constant(number(r) - 1)
        if op == "-":
            return self.upper(l)  # only on successful checked subtraction
        need(op in ("+", "*"))
        return self.upper(l).combine(op, self.upper(r))

    def prove(self, body):
        self.scan(body)
        need(self.push.keys() == self.arrays and (self.arrays or self.strings))
        need(self.loops)
        # Keep the existing single-loop indexing proof responsible for scans.
        if any(s.op == "index" for s in nodes(body)):
            need(any(len(path) >= 2 for _, path in self.push.values()))
        # No aliases, user calls, other methods, escaped owners or i32 inputs.
        allowed = {id(s.args[0]) for s in nodes(body) if s.op == "do"}
        for x in nodes(body):
            if x.op == "call" and id(x) not in allowed:
                self.byte_read(x)
            if x.op == "unary":
                raise Unknown
            if x.op in ("var", "let") and x.args[2].op == "id":
                need(name(x.args[2]) not in self.arrays)
        # Reused buffers must be cleared unconditionally at the head of
        # the outer loop, before any push. The reservation follows the clear.
        if self.reset:
            outer = [s for s in body if s.op == "while"]
            need(len(outer) == 1)
            loop = outer[0]
            prefix = loop.args[1][: len(self.reset)]
            need({id(s) for s in prefix} == {id(s) for s in self.reset.values()})
            for k in self.reset:
                need(not self.scope[k] and self.push[k][1][:1] == (id(loop),))
                self.scope[k] = (id(loop),)
        for k in sorted(self.arrays):
            limit = self.bound(k).code
            self.guards.append(f"{limit} <= NOVA_LIMIT(size_t)")
            self.reserve[k] = limit
        for x in nodes(body):
            if x.op == "binary" and x.args[0] in ("+", "*"):
                self.upper(x)
                self.safe.add(id(x))
        return self


def batches(params, ret, body, placement, types):
    try:
        need(ret == "usize" and all(t in ("usize", "String") for t in params.values()))
        if "String" in params.values():
            # Only scalar locals and immutable text inputs. Keep the two
            # specialization domains separate until mixed loops are proved.
            need(not placement)
        else:
            need(placement and all(p["above"] is None for p in placement))
        need(all(t in ("Array<usize>", "usize") for t in types))
        return Batch(params).prove(body)
    except (Unknown, KeyError, RecursionError):
        return None
