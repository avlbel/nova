"""Experimental interprocedural ranges for successful usize values.

First validate all code, then infer facts. Only facts computed for unrestricted
public arguments are allowed to change a function's own machine code.
"""

from collections import Counter
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from diagnostics01 import conjuncts, is_conjunction
from effects01 import effects, nodes
from intervals01 import FULL, arithmetic, intersect, scalar
from lookup01 import fuse
from memory01 import container_code
from compiler01 import Compiler, Function
from syntax01 import Node

if TYPE_CHECKING:
    from reduction01 import Reduction

ARRAY = "Array<usize>"


def join(values):
    if not values:
        return FULL
    return min(x[0] for x in values), max(x[1] for x in values)


class Capture(Compiler):
    def checked_function(self, k, params, ret, body):
        f = super().checked_function(k, params, ret, body)
        self.typed[k] = f.intervals
        return f


@dataclass
class Plan:
    safe: set = field(default_factory=set)
    indices: set = field(default_factory=set)
    calls: dict = field(default_factory=dict)
    values: dict = field(default_factory=dict)
    result: tuple = FULL
    total: bool = False
    array: str | None = None
    elements: tuple = FULL
    width: int | None = None
    reduction: "Reduction | None" = None


def private_array(fn, fns):
    """One unaliased local. Reject every use other than push, len or a read."""
    _, params, ret, body = fn
    if ARRAY in params.values() or ret == ARRAY:
        return None
    local = [
        r
        for r in nodes(body)
        if r.op in ("let", "var")
        and r.args[2].op == "init"
        and r.args[2].args == (ARRAY,)
    ]
    if len(local) != 1:
        return None
    key = local[0].args[0]
    allowed, uses, pushes = set(), set(), []
    for x in nodes(body):
        a = x.args
        if x.op == "id" and a[0] == key:
            uses.add(id(x))
        elif (
            x.op == "init"
            and a == (ARRAY,)
            and x is not local[0].args[2]
            or x.op in ("let", "var", "bind")
            and a[0] == key
            and x is not local[0]
        ):
            return None
        elif x.op == "index" or (x.op == "field" and a[1] == "len"):
            allowed.add(id(a[0]))
        elif x.op == "call":
            head, args = a
            if head.op == "id" and fns[head.args[0]][2] == ARRAY:
                return None
            if head.op == "field" and head.args[1] == "push":
                dst = head.args[0]
                if dst.op == "id" and dst.args[0] == key:
                    allowed.add(id(dst))
                    pushes.append(args[0])
        elif (
            x.op == "assign" or (x.op == "unary" and a[0].startswith("&"))
        ) and key in (a[0] if x.op == "assign" else a[1]).names():
            return None
    if pushes and uses <= allowed:
        return key, pushes
    return None


def length_fact(test, params):
    if test.op != "binary" or test.args[0] not in (">=", ">", "=="):
        return None
    op, left, right = test.args
    if (
        left.op == "field"
        and left.args[1] == "len"
        and left.args[0].op == "id"
        and right.op == "literal"
        and right.args[0].isdecimal()
    ):
        name = left.args[0].args[0]
        if params.get(name) == "&" + ARRAY:
            return name, int(right.args[0]) + (op == ">")
    return None


class Inference:
    def __init__(self, base, budget):
        self.base = base
        self.summaries = effects(base)
        self.plans = {}
        self.cache = {}
        self.remaining = budget
        self.fallbacks = 0

    def result(self, name, args):
        generic = self.plans[name]
        default = generic.result, generic.total
        _, params, ret, _ = self.base.fns[name]
        if (
            ret != "usize"
            or not all(t == "usize" for t in params.values())
            or all(v == FULL for v in args)
        ):
            return default
        key = name, tuple(args)
        if key not in self.cache:
            if self.remaining <= 0:
                self.fallbacks += 1
                return default
            self.remaining -= 1
            local = self.analyze(name, dict(zip(params, args)), Plan())
            self.cache[key] = (
                intersect(generic.result, local.result),
                generic.total or local.total,
            )
        return self.cache[key]

    def analyze(self, name, initial, plan):
        _, params, ret, body = self.base.fns[name]
        typed = self.base.typed[name]
        returns = []

        def expression(x, env, lengths):
            if not isinstance(x, Node):
                if isinstance(x, (list, tuple)):
                    for part in x:
                        expression(part, env, lengths)
                return FULL
            a = x.args
            value = FULL
            if x.op == "id":
                value = env.get(a[0], FULL)
            elif x.op == "call" and a[0].op == "id":
                target = a[0].args[0]
                args = [expression(arg, env, lengths) for arg in a[1]]
                if id(x) in typed:
                    value, total = self.result(target, args)
                    plan.calls[id(x)] = {
                        "site": x.pos,
                        "callee": target,
                        "arguments": args,
                        "result": value,
                        "total": total,
                    }
            elif x.op == "binary" and a[0] in ("+", "-", "*", "/", "%"):
                left = expression(a[1], env, lengths)
                right = expression(a[2], env, lengths)
                if id(x) in typed:
                    lo, hi = arithmetic(a[0], left, right, False)
                    if a[0] in ("+", "-", "*") and lo >= 0 and hi < 2**32:
                        plan.safe.add(id(x))
                    # An impossible result never licenses omission of its trap.
                    if lo <= FULL[1] and hi >= 0:
                        value = max(0, lo), min(FULL[1], hi)
            elif x.op == "index":
                expression(a[0], env, lengths)
                _, high = expression(a[1], env, lengths)
                if a[0].op == "id":
                    array = a[0].args[0]
                    if array == plan.array:
                        value = plan.elements
                    if high < lengths.get(array, 0):
                        plan.indices.add(id(x))
            elif is_conjunction(x):
                # Logical joins have the default value FULL. Preserve child
                # order and entries for any typed joins in the same tree.
                for part in conjuncts(x, joins=True):
                    if not is_conjunction(part):
                        expression(part, env, lengths)
                    elif part is not x and id(part) in typed:
                        plan.values[id(part)] = intersect(typed[id(part)], FULL)
            else:
                expression(a, env, lengths)
            if id(x) not in typed:
                return FULL
            value = intersect(typed[id(x)], value)
            plan.values[id(x)] = value
            return value

        def block(rows, env, lengths):
            env = env.copy()
            for row in rows:
                a = row.args
                if row.op in ("let", "var"):
                    value = expression(a[2], env, lengths)
                    env[a[0]] = value if row.op == "let" else FULL
                elif row.op in ("if", "while", "loop"):
                    expression(a[0], env, lengths)
                    fact = length_fact(a[0], params) if a[0] else None
                    yes = lengths.copy()
                    if fact:
                        key, size = fact
                        yes[key] = max(size, yes.get(key, 0))
                    block(a[1], env, yes)
                    block(a[2], env, lengths)
                elif row.op == "return":
                    returns.append(expression(a[0], env, lengths))
                else:
                    expression(a, env, lengths)

        def total_expr(x):
            if id(x) not in typed:
                return False
            a = x.args
            if x.op == "literal":
                return True
            if x.op == "id":
                return params.get(a[0]) == "usize"
            if x.op == "call":
                return plan.calls.get(id(x), {}).get("total", False) and all(
                    total_expr(arg) for arg in a[1]
                )
            if x.op == "binary":
                safe = id(x) in plan.safe or (
                    a[0] in ("/", "%") and plan.values.get(id(a[2]), FULL)[0] > 0
                )
                return safe and total_expr(a[1]) and total_expr(a[2])
            return False

        block(body, initial, {})
        plan.total = not self.summaries[name]["blocked"] or (
            ret == "usize"
            and all(t == "usize" for t in params.values())
            and len(body) == 1
            and body[0].op == "return"
            and total_expr(body[0].args[0])
        )
        if scalar(ret) == "usize":
            plan.result = intersect(join(returns), self.summaries[name]["range"])
        return plan

    def run(self, pack):
        for name in self.base.done:
            plan = self.analyze(name, {}, Plan())
            private = private_array(self.base.fns[name], self.base.fns)
            if private:
                key, writes = private
                bounds = join([plan.values.get(id(x), FULL) for x in writes])
                # The first pass assumed unknown reads. The second may consume
                # that invariant, but cannot strengthen the storage decision.
                plan = self.analyze(name, {}, Plan(array=key, elements=bounds))
                if pack:
                    plan.width = next(
                        (w for w in (8, 16, 32) if bounds[1] < 2**w), None
                    )
            self.plans[name] = plan
        return self.plans


class Local(Function):
    track_statements = True

    def __init__(self, comp, k, params, ret, width):
        self.values = {}
        self.width = width
        super().__init__(comp, k, params, ret)

    def eval(self, x, want=None):
        start = len(self.lines)
        v = super().eval(x, want)
        if self.comp.lookup:
            self.values[id(x)] = start, len(self.lines), v.c
        return v

    def ct(self, t):
        if self.width and t == ARRAY:
            return f"Narrow{self.width}_usize"
        return super().ct(t)

    def open_owner(self, t, p, parent=None, capacity=None):
        value = super().open_owner(t, p, parent, capacity)
        if self.width and t == ARRAY and parent is None:
            self.comp.lanes[t] -= 1
            self.comp.narrow[self.width] += 1
        return value


class Output(Compiler):
    local_class = Local

    def emit_fusion(self, name, f):
        return fuse(self.lookup[name], f)

    def checked_function(self, k, params, ret, body):
        plan = self.plans[k]
        f = self.local_class(self, k, params, ret, plan.width)
        f.block(body, set())
        arithmetic_sites = []
        indices = []
        for i, site in f.arithmetic_sites.items():
            if site in plan.safe and self.eliminate:
                f.lines[i] = ""
                arithmetic_sites.append(site)
            elif plan.reduction and site in plan.reduction.bounds:
                f.lines[i] = plan.reduction.guard(site, f.lines[i])
        for i, site in f.index_sites.items():
            if site in plan.indices and self.eliminate:
                f.lines[i] = f.fast[i]
                indices.append(site)
        fused = self.eliminate and k in self.lookup and self.emit_fusion(k, f)
        self.trace[k] = {
            "fused": fused,
            "result": plan.result if scalar(ret) == "usize" else None,
            "calls": list(plan.calls.values()),
            "overflow_checks_removed": len(arithmetic_sites),
            "index_checks_removed": len(indices),
            "local": plan.array,
            "element_range": plan.elements if plan.array else None,
            "storage_bits": plan.width,
        }
        if plan.reduction:
            plan.reduction.finish(self.trace[k], f)
        return f

    def declarations(self, peak=None):
        code = super().declarations(peak)
        for width, lanes in self.narrow.items():
            code += container_code(
                f"Narrow{width}_usize",
                f"uint{width}_t",
                False,
                lanes,
                limit_type="size_t",
            )
        return code


def optimize(source, *, pack=True, eliminate=True, budget=128, fuse_lookup=False):
    """No entry assumptions. Contexts refine results only at individual calls."""
    if fuse_lookup:
        from ir01 import IR, Frontend, checks

        base = Frontend(source, compact=False)
        base.functions = {}
    else:
        base = Capture(source, compact=False)
    base.typed = {}
    base.build(library=True)
    inference = Inference(base, budget)
    plans = inference.run(pack)
    final = Output(source, compact=False)
    # Plans use node identity. Reuse the validated, read-only syntax tree.
    final.program, final.fns = base.program, base.fns
    final.records, final.entities = base.records, base.entities
    final.plans, final.eliminate = plans, eliminate
    final.lookup = {}
    if fuse_lookup and eliminate:
        # Keep the original API's storage and guard counters. Use IR proofs
        # only to decide whether the two loops may share an iteration.
        for name, plan in plans.items():
            if plan.array:
                graph = final.lookup[name] = IR(inference, name)
                checks(graph, Plan(), normalize=True)
    final.narrow, final.trace = Counter(), {}
    final.build(library=True)
    return final, {
        "functions": final.trace,
        "contexts": len(inference.cache),
        "fallbacks": inference.fallbacks,
    }
