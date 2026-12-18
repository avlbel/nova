"""Experimental propagation from known target outcomes through simple return expressions."""
from dataclasses import dataclass
import operator

from impact.arguments.mapping import MAX, select_inputs
from impact.guards.extract import extract, Plan
from impact.guards.study import DOMAIN

OPS = {"+": operator.add, "-": operator.sub, "*": operator.mul,
       "/": operator.floordiv, "%": operator.mod}


@dataclass(frozen=True)
class Trap:
    reason: str
    site: str


@dataclass
class Effects:
    before: Plan
    after: Plan

    def summary(self):
        result = self.before.summary()
        if not self.before.reason:
            for i, route in enumerate(result["routes"]):
                route["return"] = [
                    [op, "left" if left else "right", other.text, site, new_site]
                    for (op, left, other, site), (_, _, _, new_site)
                    in zip(self.before.returns[i], self.after.returns[i], strict=True)]
        return result


def analyze(before, after, entry, target, *, offsets=False, bindings=False):
    # Shape comparison ignores positions. Collect actual sites from both revisions.
    def plan(a, b):
        return extract(a, b, entry, target, arguments=True, returns=True,
                       offsets=offsets, bindings=bindings)
    old = plan(before, after)
    new = plan(after, before) if not old.reason else old
    if new.reason:
        return Effects(new, new)
    return Effects(old, new)


def propagate(steps, x, value):
    if isinstance(value, Trap):
        return value, 0
    if type(value) is not int or not 0 <= value <= MAX:
        raise ValueError("expected 64-bit usize or trap")
    count = 0
    for op, left, other, site in steps:
        a, b = value, other.value(x)
        if not left:
            a, b = b, a
        count += 1
        if op in ("/", "%") and b == 0:
            return Trap("zero divisor", site), count
        value = OPS[op](a, b)
        if not 0 <= value <= MAX:
            return Trap("overflow", site), count
    return value, count


def predict(effects, x, values):
    """Return paired consumer outcomes (None for bypass) and arithmetic step count."""
    call = effects.before.call_at(x)
    if call is None:
        return None, 0
    route, actual = call
    if actual not in values:
        raise ValueError("missing target outcomes")
    v, w = values[actual]
    a, n = propagate(effects.before.returns[route], x, v)
    b, m = propagate(effects.after.returns[route], x, w)
    return (a, b), n + m


def injective_steps(steps, x):
    """Sufficient condition for distinct successful outputs. Traps may coincide."""
    count = 0
    for op, left, other, _ in steps:
        count += 1
        if op in ("+", "-") or (op == "*" and other.value(x) != 0):
            continue
        if op == "/" and left and other.value(x) == 1:
            continue
        return False, count
    return True, count


def rank_bit(effects, changed):
    """Only a difference bit. Prefer operations injective on successful inputs."""
    plan = effects.before
    prior = select_inputs(changed, plan)
    first, rest = [], []
    count = 0
    if not plan.reason:
        for x in DOMAIN:
            call = plan.call_at(x)
            if call is None or call[1] not in changed:
                continue
            ok, n = injective_steps(plan.returns[call[0]], x)
            count += n
            (first if ok else rest).append(x)
    return list(dict.fromkeys(first + rest + prior))[:3], count


def choose(effects, values):
    changed = {x for x in DOMAIN if x in values and values[x][0] != values[x][1]}
    plan = effects.before
    prior = select_inputs(changed, plan)
    counts = dict(calls=0, steps=0, visible=0)
    if plan.reason:
        return prior, counts
    visible = []
    for x in DOMAIN:
        # Even equal return values can trigger diagnostics at different positions.
        pair, n = predict(effects, x, values)
        if pair is not None:
            counts["calls"] += 1
            counts["steps"] += n
            if pair[0] != pair[1]:
                visible.append(x)
    counts["visible"] = len(visible)
    return list(dict.fromkeys(visible + prior))[:3], counts
