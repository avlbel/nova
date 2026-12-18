"""Adapt either of the existing conservative plans to the research CLI."""
from dataclasses import dataclass

from impact.delta.conditions import compare
from impact.delta.selection import rank
from impact.direct.study import orders
from impact.guards.study import DOMAIN
from impact.returns.effects import analyze as chains
from impact.reuse.plan import analyze
from impact.staged.order import Run, schedule


@dataclass
class Route:
    plan: object
    reason: str = ""
    delta: object = None

    def arguments(self, x):
        if self.delta is None:
            return tuple(expr.value(x) for expr in self.plan.before.arguments)
        arg = self.plan.before.argument_at(x)
        return () if arg is None else (arg,)

    def direct(self):
        if self.delta is None:
            return orders(self.plan)["spread"]
        seen = set()
        first, rest, reserve = [], [], []
        for x in DOMAIN:
            a = self.plan.before.argument_at(x)
            if a is None or not self.delta.matches(a):
                reserve.append(x)
            elif a not in seen:
                first.append(x)
                seen.add(a)
            else:
                rest.append(x)
        return first + rest + reserve

    def request(self, method, budget, fetch):
        if self.delta is None:
            return schedule(self.plan, method, budget, fetch)
        data = {}

        def query(args):
            if data or len(set(args)) != len(args) or len(args) > budget:
                raise ValueError("invalid single-call order")
            data.update(fetch(args))
            return data

        s, _ = rank(self.plan, self.delta, query, budget, True)
        return Run(s, [tuple(s.queries)] if s.queries else [], data)


def route(a, b, entry, target, allow_chains):
    plan = analyze(a, b, entry, target)
    if not plan.reason or not allow_chains:
        return Route(plan, plan.reason)
    delta = compare(a, b, target)
    if delta.reason:
        return Route(None, "target: " + delta.reason)
    effects = chains(a, b, entry, target, offsets=True, bindings=True)
    return Route(effects, effects.before.reason, delta)
