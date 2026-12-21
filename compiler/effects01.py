"""Experimental, opt-in field elimination on validated Nova ASTs."""

from collections import defaultdict
from copy import deepcopy

from demand01 import Flow, log_site
from intervals01 import FULL, arithmetic
from compiler01 import Compiler
from syntax01 import Node


def nodes(x):
    if isinstance(x, Node):
        yield x
        yield from nodes(x.args)
    elif isinstance(x, (tuple, list)):
        for y in x:
            yield from nodes(y)


class Unknown(Exception):
    """No certificate for this expression. Its evaluation must remain."""


def scalar(x, env, summaries):
    """Bounds of a total, effect-free usize expression in a usize context."""
    a = x.args
    if x.op == "id" and a[0] in env:
        return env[a[0]]
    if x.op == "literal" and a[0].isdecimal():
        return (int(a[0]),) * 2
    if x.op == "call" and a[0].op == "id":
        effect = summaries[a[0].args[0]]
        if effect["blocked"]:
            raise Unknown(*effect["blocked"])
        for arg in a[1]:
            scalar(arg, env, summaries)
        return effect["range"]
    if x.op == "binary" and a[0] in ("+", "-", "*", "/", "%"):
        op, lhs, rhs = a
        left = scalar(lhs, env, summaries)
        right = scalar(rhs, env, summaries)
        if op in ("/", "%") and right[0] == 0:
            raise Unknown("possible_zero_divisor")
        lo, hi = arithmetic(op, left, right, False)
        # Portable proof, including 32-bit usize. Never assume wraparound.
        if lo < 0 or (op in ("+", "*") and hi >= 2**32):
            raise Unknown("possible_overflow")
        return lo, hi
    raise Unknown("unproved_expression")


def prove(params, body, summaries):
    """Abstractly execute a bounded subset, with a shared instruction budget."""
    env = dict.fromkeys(params, FULL)
    remaining = 512

    def step():
        nonlocal remaining
        remaining -= 1
        if remaining < 0:
            raise Unknown("proof_budget")

    def block(rows, nested=False):
        before = set(env)
        for row in rows:
            step()
            a = row.args
            if row.op in ("let", "var") and a[1] == "usize":
                env[a[0]] = scalar(a[2], env, summaries)
            elif row.op == "assign" and a[0].op == "id" and a[0].args[0] in env:
                env[a[0].args[0]] = scalar(a[1], env, summaries)
            elif row.op == "while" and a[0].op == "binary" and a[0].args[0] == "<":
                _, left, right = a[0].args
                if left.op != "id" or left.args[0] not in env:
                    raise Unknown("unproved_condition_type")
                while True:
                    step()
                    lo, hi = scalar(left, env, summaries)
                    low, high = scalar(right, env, summaries)
                    if lo >= high:
                        break
                    if hi >= low:
                        raise Unknown("uncertain_loop")
                    block(a[1], nested=True)
            else:
                raise Unknown("unproved_statement")
        if not nested:
            return
        for key in set(env) - before:
            del env[key]

    if not body or body[-1].op != "return":
        raise Unknown("unproved_return")
    block(body[:-1])
    return scalar(body[-1].args[0], env, summaries)


def effects(base):
    """Summarize callees first. Do not equate absence of traps with termination."""
    summaries = {}
    for key in base.done:
        _, params, result, body = base.fns[key]
        info = base.info[key]
        loops = False
        calls = set()
        for x in nodes(body):
            loops |= x.op in ("while", "loop")
            if x.op == "call" and x.args[0].op == "id":
                calls.add(x.args[0].args[0])
        blocked = []
        if info["writes"]:
            blocked.append("writes")
        if info["placement"]:
            blocked.append("allocation")
        if info["unknown_effects"]:
            blocked.append("unknown_effects")
        if result != "usize" or any(t != "usize" for t in params.values()):
            blocked.append("unsupported_signature")
        diverges = loops or any(summaries[k]["may_diverge"] for k in calls)
        trap = info["may_trap"]
        bounds = FULL
        proof = None
        if not blocked:
            try:
                bounds = prove(params, body, summaries)
                diverges = trap = False
                proof = "intervals"
            except Unknown:
                # The frontend proves the absence of checked operations.
                # Require closed, terminating dependencies as well.
                if any(summaries[k]["blocked"] for k in calls):
                    blocked.append("unproved_dependency")
                if not blocked and not trap and not diverges:
                    proof = "acyclic"
        if trap:
            blocked.append("may_trap")
        if diverges:
            blocked.append("may_diverge")
        summaries[key] = {
            "reads": info["reads"],
            "writes": info["writes"],
            "may_trap": trap,
            "may_diverge": diverges,
            "blocked": blocked,
            "proof": proof,
            "range": bounds,
        }
    return summaries


def producer(base, fn):
    """Find ordinary record constructors and single, append-only emitters."""
    _, params, result, body = fn
    if not body:
        return None
    tail = body[-1]
    if tail.op == "return" and result in base.records:
        record = tail.args[0]
    elif result == "void" and params and tail.op == "do":
        head, args = tail.args[0].args
        out = next(reversed(params))
        if (
            head.op != "field"
            or head.args[1] != "push"
            or head.args[0].op != "id"
            or head.args[0].args[0] != out
            or len(args) != 1
            or sum(name == out for row in body for name in row.names()) != 1
        ):
            return None
        record = args[0]
        if record.op != "record" or params[out] != f"&mut Array<{record.args[0]}>":
            return None
    else:
        return None
    if record.op != "record" or set(base.records[record.args[0]].values()) != {"usize"}:
        return None
    for row in body[:-1]:
        if row.op != "let":
            return None
        _, typ, rhs = row.args
        if typ == "usize":
            continue
        if not (
            typ is None
            and rhs.op == "call"
            and rhs.args[0].op == "id"
            and base.fns[rhs.args[0].args[0]][2] == "usize"
        ):
            return None
    return record


class ResultFlow(Flow):
    """Extend array demand to record-valued functions in the same graph."""

    def visit(self, x, env):
        value = super().visit(x, env)
        if isinstance(x, Node) and x.op == "call":
            head = x.args[0]
            if head.op == "id" and head.args[0] in self.results:
                value = self.node("result", x.pos, self.record)
                self.calls.append((head, value))
        return value


def sites(base):
    groups = defaultdict(set)
    for name, fn in base.fns.items():
        rec = producer(base, fn)
        if rec:
            groups[rec.args[0]].add(name)
    for record, names in groups.items():
        results = {k for k in names if base.fns[k][2] == record}
        summaries = {}
        for caller in base.done:
            flow = ResultFlow(record, base.records[record], names - results, summaries)
            flow.results = results
            inputs, needs = flow.analyze(base.fns[caller])
            for i, value in inputs.items():
                summaries[caller, i] = needs[value]
            for head, value in flow.calls:
                yield caller, head, frozenset(needs[value])


def project(base, fn, wanted, summaries):
    """Remove only certified expressions. Keep order, push and diagnostics."""
    fn = deepcopy(fn)
    _, params, _, body = fn
    rec = producer(base, fn)
    env = {k: FULL for k, t in params.items() if t == "usize"}
    for row in body[:-1]:
        env[row.args[0]] = FULL
    skipped = []
    kept = {}

    def removable(key, x):
        try:
            scalar(x, env, summaries)
        except Unknown as error:
            kept[key] = list(error.args)
            return False
        skipped.append(key)
        return True

    fields = rec.args[1]
    for i, (key, expr) in enumerate(fields):
        if key not in wanted and removable(key, expr):
            fields[i] = key, Node(expr.pos, "literal", ("0",))
    live = set(rec.names())
    for i in reversed(range(len(body) - 1)):
        key, _, expr = body[i].args
        if key not in live and removable("let " + key, expr):
            del body[i]
        else:
            live.update(expr.names())
    return fn, skipped, kept


def optimize(source, *, budget=8, prove_arithmetic=False, **options):
    """Compile a closed Nova library; keep the original ABI and public producers."""
    base = Compiler(source, **options)
    base.build(library=True)
    summaries = effects(base)
    trace = {"effects": summaries, "sites": []}
    changes = {}
    extra = {}
    cache = {}
    for caller, head, wanted in sites(base):
        key = head.args[0]
        sig = key, wanted
        if sig not in cache:
            fn = base.fns[key]
            target, skipped, kept = key, [], {}
            if (
                wanted < base.records[producer(base, fn).args[0]].keys()
                and len(extra) < budget
            ):
                variant, skipped, kept = project(base, fn, wanted, summaries)
                if skipped:
                    target = f"novaEffects{len(extra)}_{key}"
                    if target in base.fns or target in base.records:
                        raise ValueError("effect variant name collision")
                    extra[target] = variant
            cache[sig] = target, skipped, kept
        target, skipped, kept = cache[sig]
        log_site(trace, caller, head, key, wanted, target)
        trace["sites"][-1].update(skipped=skipped, kept=kept)
        if target != key:
            changes[head.pos] = (key, target)
    certified = sorted(
        k
        for k, summary in summaries.items()
        if prove_arithmetic and summary["proof"] == "intervals"
    )
    trace["certified_arithmetic"] = certified
    if not changes and not certified:
        return base, trace
    final = Compiler(source, **options)
    final._proved_scalar_arithmetic = frozenset(certified)
    for fn in final.fns.values():
        for x in nodes(fn[3]):
            if x.op == "call" and x.args[0].op == "id" and x.args[0].pos in changes:
                head = x.args[0]
                old, new = changes.pop(head.pos)
                if head.args != (old,):
                    raise ValueError("unexpected call site")
                head.args = (new,)
    if changes:
        raise ValueError("unresolved call site")
    final.fns.update(extra)
    final.build(library=True)
    return final, trace
