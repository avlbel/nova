"""Opt-in straight-line fallback for #78. Each operation has its own slot."""
from dataclasses import dataclass

from impact.budget.sampling import Selection
from impact.compare import shape
from impact.delta.conditions import compare
from impact.guards.extract import INPUT, Unsupported, pure
from impact.guards.study import DOMAIN
from impact.returns.effects import MAX, OPS, Trap
from nova01 import Compiler, Error


@dataclass
class Program:
    code: list
    result: int
    arguments: list

    def summary(self):
        return dict(code=self.code, result=self.result, arguments=[e.text for e in self.arguments])


@dataclass
class Plan:
    before: Program | None = None
    after: Program | None = None
    delta: object = None
    reason: str = ""

    def summary(self):
        if self.reason:
            return dict(status="unknown", reason=self.reason)
        return dict(status="known", before=self.before.summary(), after=self.after.summary())


def lower(function, target):
    _, params, ret, body = function
    if list(params.values()) != ["usize"] or ret != "usize":
        raise Unsupported("expected (usize) -> usize")
    param = next(iter(params))
    env = {param: 0}
    code = [("input",)]
    arguments = []
    remaining = 128

    def expression(node):
        nonlocal remaining
        remaining -= 1
        if remaining < 0:
            raise Unsupported("expression budget")
        if node.op == "id" and node.args[0] in env:
            return env[node.args[0]]
        if node.op == "literal" and node.args[0].isdigit():
            code.append(("constant", int(node.args[0])))
        elif node.op == "call":
            callee, args = node.args
            if callee.op != "id" or callee.args[0] != target or len(args) != 1:
                raise Unsupported("expected direct target call")
            if len(arguments) >= 2:
                raise Unsupported("more than two calls")
            # Arguments are total on the full type and independent of prior answers.
            arg = pure(args[0], {param: INPUT}, offsets=True)
            if arg.steps is None:
                raise Unsupported("need parameter-derived argument")
            code.append(("call", len(arguments), node.pos))
            arguments.append(arg)
        elif node.op == "binary" and node.args[0] in OPS:
            op, left, right = node.args
            a = expression(left)
            b = expression(right)
            if code[a][0] == code[b][0] == "constant":
                raise Unsupported("need usize context")
            code.append((op, a, b, node.pos))
        else:
            raise Unsupported("unsupported expression at " + node.pos)
        return len(code)-1

    for stmt in body:
        if stmt.op == "let":
            name, annotation, value = stmt.args
            if annotation and annotation != "usize":
                raise Unsupported("unsupported write at " + stmt.pos)
            slot = expression(value)
            if code[slot][0] == "constant":
                raise Unsupported("literal binding")
            env[name] = slot
        elif stmt.op == "return":
            result = expression(stmt.args[0])
            break
        else:
            raise Unsupported("unsupported statement at " + stmt.pos)
    else:
        raise Unsupported("missing return")
    live = {result}
    for i in reversed(range(1, len(code))):
        if i not in live:
            raise Unsupported("unused operation")
        if code[i][0] in OPS:
            live.update(code[i][1:3])
    if not arguments:
        raise Unsupported("no target call")
    return Program(code, result, arguments)


def analyze(before, after, entry, target):
    """Call only after a refusal of the previous consumer model."""
    try:
        delta = compare(before, after, target)
        if delta.reason:
            raise Unsupported("target: " + delta.reason)
        old, new = Compiler(before), Compiler(after)
        for c in (old, new):
            c.build(library=True)
        if entry == target or entry not in old.fns or old.fns.keys() != new.fns.keys():
            raise Unsupported("changed interface")
        for name, (_, params, ret, body) in old.fns.items():
            _, params2, ret2, body2 = new.fns[name]
            if params != params2 or ret != ret2 or (name != target and shape(body) != shape(body2)):
                raise Unsupported("change outside target")
        return Plan(lower(old.fns[entry], target), lower(new.fns[entry], target), delta)
    except Unsupported as exc:
        return Plan(reason=str(exc))
    except Error as exc:
        return Plan(reason=f"{exc.code} at {exc.pos}")
    except RecursionError:
        return Plan(reason="depth limit")


def replay(program, x, answers):
    """One revision in source order. Missing answers raise KeyError, never imply equality."""
    if type(x) is not int or not 0 <= x <= MAX:
        raise ValueError("expected usize")
    values, trace, steps = [x], [], 0
    for op, *args in program.code[1:]:
        if op == "constant":
            value = args[0]
        elif op == "call":
            arg = program.arguments[args[0]].value(x)
            trace.append(arg)
            value = answers[arg]
            if isinstance(value, Trap):
                return value, tuple(trace), steps
            if type(value) is not int or not 0 <= value <= MAX:
                raise ValueError("expected target outcome")
        else:
            i, j, site = args
            a, b = values[i], values[j]
            steps += 1
            if op in ("/", "%") and b == 0:
                return Trap("zero divisor", site), tuple(trace), steps
            value = OPS[op](a, b)
            if not 0 <= value <= MAX:
                return Trap("overflow", site), tuple(trace), steps
        values.append(value)
    return values[program.result], tuple(trace), steps


def select(plan, cap, joint, fetch):
    """Query distinct arguments once. A full table also contains the original domain."""
    if plan.reason or (cap is not None and (type(cap) is not int or cap < 0)):
        raise ValueError("need a known plan and nonnegative cap or None")
    calls = [tuple(e.value(x) for e in plan.before.arguments) for x in DOMAIN]
    groups = {}
    for x, args in enumerate(calls):
        for arg in dict.fromkeys(args):
            groups.setdefault(arg, []).append(x)
    if cap is None:
        queries = list(dict.fromkeys([*DOMAIN, *sorted(groups)]))
    else:
        order = {}
        for arg, xs in groups.items():
            if plan.delta.matches(arg):
                order[arg] = None
                if joint:
                    for x in xs:
                        order.update(dict.fromkeys(calls[x]))
        order.update(dict.fromkeys(groups))
        queries = list(order)[:cap]
    pairs = fetch(tuple(queries))
    if set(pairs) != set(queries):
        raise ValueError("batch mismatch")
    answers = [{a: v[rev] for a, v in pairs.items()} for rev in (0, 1)]
    predictions, reserve, steps = {}, [], 0
    for x, args in enumerate(calls):
        # Conservative even if a trap could make the second answer unnecessary.
        if not all(a in pairs for a in args):
            reserve.append(x)
            continue
        v, _, n = replay(plan.before, x, answers[0])
        w, _, m = replay(plan.after, x, answers[1])
        predictions[x] = v, w
        steps += n + m
    visible = [x for x, (v, w) in predictions.items() if v != w]
    xs = list(dict.fromkeys(visible + reserve + list(DOMAIN)))[:3]
    coverage = "partial" if reserve else "complete"
    return Selection(coverage, len(groups), queries, predictions, steps, visible, xs)
