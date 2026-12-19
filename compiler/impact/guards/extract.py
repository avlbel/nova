"""Experimental, conservative extraction of call-entry conditions from Nova 0.1."""
import argparse
import json
import operator
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from impact.compare import calls, shape
from intervals01 import ranged
from impact.checked import validated
from nova01 import Error

OPS = {"%": operator.mod, "/": operator.floordiv, "<": operator.lt, ">": operator.gt,
       "<=": operator.le, ">=": operator.ge, "==": operator.eq, "!=": operator.ne,
       "&&": lambda a, b: a and b, "||": lambda a, b: a or b}


class Unsupported(ValueError):
    pass


@dataclass(frozen=True)
class Expr:
    text: str
    value: Callable
    steps: tuple | None = None  # Transformations from the entry parameter only.

    def negate(self):
        return Expr("!" + self.text, lambda x: not self.value(x))


INPUT = Expr("x", lambda x: x, ())


@dataclass
class Plan:
    routes: list
    reason: str = ""
    arguments: list | None = None
    returns: list | None = None

    def call_at(self, x):
        """Return (route index, actual value), or None for a known bypass."""
        if self.reason:
            raise ValueError(self.reason)
        if type(x) is not int or not 0 <= x < 2**64:
            raise ValueError("usize input required")
        for i, (_, terms) in enumerate(self.routes):
            if all(t.value(x) for t in terms):
                return i, x if self.arguments is None else self.arguments[i].value(x)
        return None

    def argument_at(self, x):
        call = self.call_at(x)
        return call[1] if call is not None else None

    def reaches(self, x):
        return self.call_at(x) is not None

    def summary(self):
        if self.reason:
            return dict(status="unknown", reason=self.reason)
        routes = [
            dict(path=list(path), when=" && ".join(t.text for t in terms) or "true")
            for path, terms in self.routes]
        if self.arguments is not None:
            for route, expr in zip(routes, self.arguments, strict=True):
                route["argument"] = expr.text
        return dict(status="known", routes=routes)


def upper_bound(steps):
    """A bound for every entry usize, independent of the sampled consumer domain."""
    high = 2**64 - 1
    for op, n in steps:
        if op == "/":
            high //= n
        elif op == "%":
            high = min(high, n - 1)
        elif op == "+":
            high += n
            if high >= 2**64:
                raise Unsupported("possible usize overflow in argument")
        else:
            raise Unsupported("unknown argument operation")
    return high


def pure(node, env, *, offsets=False):
    """Only total, side-effect-free operations. Both operands can safely be inspected."""
    args = node.args
    if node.op == "id" and args[0] in env:
        return env[args[0]]
    if node.op == "literal" and args[0].isdigit():
        n = int(args[0])
        return Expr(str(n), lambda x: n)
    if node.op == "unary" and args[0] == "!":
        return pure(args[1], env).negate()
    if offsets and node.op == "binary" and args[0] == "+":
        _, lhs, rhs = args
        if lhs.op == "literal":
            lhs, rhs = rhs, lhs
        if rhs.op != "literal" or not rhs.args[0].isdigit():
            raise Unsupported("expected literal offset at " + node.pos)
        base = pure(lhs, env, offsets=True)
        if base.steps is None:
            raise Unsupported("offset requires a usize parameter")
        n = int(rhs.args[0])
        steps = base.steps + (("+", n),)
        upper_bound(steps)
        text = f"({base.text} + {n})"
        if len(text) > 1024:
            raise Unsupported("expression budget")
        return Expr(text, lambda x: base.value(x) + n, steps)
    if node.op == "binary" and args[0] in OPS:
        op, lhs, rhs = args
        if op in ("/", "%") and (rhs.op != "literal" or not rhs.args[0].isdigit() or int(rhs.args[0]) == 0):
            raise Unsupported("divisor must be a positive literal")
        a, b = pure(lhs, env, offsets=offsets), pure(rhs, env, offsets=offsets)
        if len(a.text) + len(b.text) > 1024:
            raise Unsupported("expression budget")
        steps = None
        if op in ("/", "%") and a.steps is not None:
            steps = a.steps + ((op, int(b.text)),)
        return Expr(f"({a.text} {op} {b.text})", lambda x: OPS[op](a.value(x), b.value(x)), steps)
    raise Unsupported("unsupported or potentially trapping expression at " + node.pos)


def return_call(node, env, arguments, steps=None, *, offsets=False):
    """Follow one call in a return expression. Outer arithmetic runs after the call."""
    if node.op == "call":
        name, args = node.args
        if name.op != "id" or len(args) != 1:
            raise Unsupported("transformed argument or indirect call")
        actual = pure(args[0], env, offsets=offsets)
        if actual.steps is None or (not arguments and actual is not INPUT):
            raise Unsupported("transformed argument or indirect call")
        return name.args[0], actual
    if node.op == "binary" and node.args[0] in ("+", "-", "*", "/", "%"):
        op, a, b = node.args
        for inside, outside, left in ((a, b, True), (b, a, False)):
            if any(calls(inside)):
                other = pure(outside, env)
                call = return_call(inside, env, arguments, steps, offsets=offsets)
                if steps is not None:
                    steps.append((op, left, other, node.pos))
                return call
    pure(node, env)
    return None


def consume(node, name, env, steps):
    """Exactly one use along a binary expression spine. No bound result is in env."""
    if node.op == "id" and node.args[0] == name:
        return
    if node.op == "binary" and node.args[0] in ("+", "-", "*", "/", "%"):
        op, lhs, rhs = node.args
        left = name in lhs.names()
        inside, outside = (lhs, rhs) if left else (rhs, lhs)
        # Reject any second use, other call or possibly trapping sibling.
        other = pure(outside, env)
        consume(inside, name, env, steps)
        steps.append((op, left, other, node.pos))
        return
    raise Unsupported("expected single use of bound result at " + node.pos)


def continuation(tail, name, env, steps):
    """Record the original arithmetic sites without substituting or repeating the call."""
    for stmt in tail:
        if stmt.op == "return":
            consume(stmt.args[0], name, env, steps)
            return
        if stmt.op != "let":
            raise Unsupported("nonlinear use of bound result at " + stmt.pos)
        next_name, annotation, value = stmt.args
        if ranged(annotation):
            raise Unsupported("possible range write trap at " + stmt.pos)
        consume(value, name, env, steps)
        name = next_name
    raise Unsupported("missing local return")


class Walker:
    def __init__(self, functions, target, arguments, returns=False, *, offsets=False, bindings=False):
        self.functions, self.target = functions, target
        self.routes = []
        self.arguments = [] if arguments else None
        self.returns = [] if returns else None
        self.offsets, self.bindings = offsets, bindings
        self.pending = ()
        self.remaining = 256

    def enter(self, name, path, terms, actual):
        if name in path or len(path) >= 16:
            raise Unsupported("cycle or depth limit")
        if name not in self.functions:
            raise Unsupported("unknown callee")
        _, params, ret, body = self.functions[name]
        if list(params.values()) != ["usize"] or ret != "usize":
            raise Unsupported("expected (usize) -> usize")
        path = (*path, name)
        if name == self.target:
            self.routes.append((path, terms))
            if self.arguments is not None:
                self.arguments.append(actual)
            if self.returns is not None:
                self.returns.append(self.pending)
        elif self.block(body, {next(iter(params)): actual}, path, terms):
            raise Unsupported("incomplete return")

    def block(self, body, env, path, terms):
        # Surviving paths flow into the following statement. Branch-local bindings expire.
        live = [terms]
        for index, stmt in enumerate(body):
            if not live:
                break
            self.remaining -= len(live)
            if self.remaining < 0:
                raise Unsupported("path budget")
            if stmt.op == "let":
                name, annotation, value = stmt.args
                if self.returns is not None and ranged(annotation):
                    raise Unsupported("possible range write trap at " + stmt.pos)
                if not self.bindings or value.op != "call":
                    env[name] = pure(value, env, offsets=self.offsets)
                    continue
                tail = body[index+1:]
                self.remaining -= len(tail) * len(live)
                if self.remaining < 0:
                    raise Unsupported("path budget")
                steps = []
                call = return_call(value, env, self.arguments is not None, steps, offsets=self.offsets)
                continuation(tail, name, env, steps)
            elif stmt.op == "return":
                steps = [] if self.returns is not None else None
                call = return_call(stmt.args[0], env, self.arguments is not None, steps, offsets=self.offsets)
            elif stmt.op == "if":
                cond, yes, no = stmt.args
                expr = pure(cond, env)
                rest = []
                for guard in live:
                    rest.extend(self.block(yes, env.copy(), path, (*guard, expr)))
                    rest.extend(self.block(no, env.copy(), path, (*guard, expr.negate())))
                live = rest
                continue
            else:
                raise Unsupported("unsupported statement " + stmt.op)
            if call:
                callee, actual = call
                outer = self.pending
                if steps:
                    self.pending = tuple(steps) + outer
                for guard in live:
                    self.enter(callee, path, guard, actual)
                self.pending = outer
            elif self.pending:
                # An outer operation could trap even on a path missing the target.
                raise Unsupported("arithmetic after target bypass")
            return []
        return live


def extract(before, after, entry, target, *, arguments=False, returns=False, offsets=False, bindings=False):
    """Only consumer chains unchanged across the two validated revisions."""
    try:
        modules = []
        for c in validated(before, after):
            if c.records or c.entities:
                raise Unsupported("records or entities")
            modules.append(c)
        old, new = modules
        if entry == target or not {entry, target} <= old.fns.keys() or old.fns.keys() != new.fns.keys():
            raise Unsupported("missing or changed interface")
        for name, (_, params, ret, body) in old.fns.items():
            _, params2, ret2, body2 = new.fns[name]
            if params != params2 or ret != ret2 or (name != target and shape(body) != shape(body2)):
                raise Unsupported("change outside target body")
        if list(old.fns[target][1].values()) != ["usize"] or old.fns[target][2] != "usize":
            raise Unsupported("expected (usize) -> usize")
        if (offsets or bindings) and not (arguments and returns):
            raise Unsupported("extensions require argument and return analysis")
        walker = Walker(old.fns, target, arguments, returns, offsets=offsets, bindings=bindings)
        walker.enter(entry, (), (), INPUT)
        return Plan(walker.routes, arguments=walker.arguments, returns=walker.returns)
    except Error as err:
        return Plan([], f"{err.code} at {err.pos}")
    except Unsupported as err:
        return Plan([], str(err))
    except RecursionError:
        return Plan([], "recursion limit")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("entry")
    parser.add_argument("target")
    args = parser.parse_args()
    result = extract(args.before.read_text(), args.after.read_text(), args.entry, args.target)
    print(json.dumps(result.summary(), indent=2))
    sys.exit(1 if result.reason else 0)
