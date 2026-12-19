"""Report ordinary C guards for one Nova function. No source transformations or execution."""

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from intervals01 import arithmetic, bounds, scalar, ranged
from nova01 import Compiler, Error, Function

OPS = ("+", "-", "*", "/", "%")


@dataclass
class Site:
    at: str
    reason: str
    node: object
    index: int
    line: str


class Trace(Function):
    def __init__(self, comp, k, params, ret):
        self.events = []
        self.active = None
        self.types = {}
        super().__init__(comp, k, params, ret)

    def guard(self, cond, msg, p):
        super().guard(cond, msg, p)
        node = self.active if msg in ("overflow", "zero divisor") else None
        self.events.append(Site(p, msg, node, len(self.lines) - 1, self.lines[-1]))

    def binary(self, node, want):
        previous = self.active
        self.active = node
        try:
            result = super().binary(node, want)
        finally:
            self.active = previous
        self.types[id(node)] = result.t
        return result


class TraceCompiler(Compiler):
    def __init__(self, text):
        super().__init__(text)
        self.trace = {}

    def checked_function(self, k, params, ret, body):
        f = Trace(self, k, params, ret)
        if not f.block(body, set()) and ret != "void":
            raise Error(self.fns[k][0], "missing return")
        self.trace[k] = f
        return f


def constant(node):
    if node.op == "literal" and node.args[0].isdecimal():
        return int(node.args[0])
    return None


def round_down(node):
    """Recognise (v / D) * D with a positive constant, after type checking."""
    if node.op != "binary" or node.args[0] != "*":
        return None
    _, a, b = node.args
    d = constant(b)
    if d and a.op == "binary" and a.args[0] == "/" and constant(a.args[2]) == d:
        return a.args[1], d
    return None


def model(fn, limit):
    at, params, ret, body = fn
    if len(params) != 1 or ret != "usize" or len(body) != 1 or body[0].op != "return":
        return None
    name, t = next(iter(params.items()))
    if scalar(t) != "usize":
        return None
    if ranged(t) and bounds(t)[1] > limit:
        raise ValueError("range outside selected word")
    root = body[0].args[0]
    nodes = []
    stack = [root]
    while stack:
        node = stack.pop()
        n = constant(node)
        if n is not None:
            if n > limit:
                raise ValueError("literal outside selected word")
        elif node.op == "binary" and node.args[0] in OPS:
            stack.extend(node.args[1:])
        elif node.op != "id" or node.args[0] != name:
            return None
        nodes.append(node)
    return name, t, list(reversed(nodes))


def stop(nodes, x, limit):
    """A first failing operation, identified by AST identity even at a shared column."""
    values = {}
    for node in nodes:
        if node.op == "literal":
            value = constant(node)
        elif node.op == "id":
            value = x
        else:
            op, left, right = node.args
            a, b = values[id(left)], values[id(right)]
            if op in ("/", "%") and b == 0:
                return node
            if op == "+":
                value = a + b
            elif op == "-":
                value = a - b
            elif op == "*":
                value = a * b
            elif op == "/":
                value = a // b
            else:
                value = a % b
            if value < 0 or value > limit:
                return node
        values[id(node)] = value
    return None


def probes(plan, limit):
    name, t, nodes = plan
    lo, hi = bounds(t)
    hi = min(hi, limit)
    choices = [lo, lo + 1, hi, hi - 1]
    for node in nodes:
        k = constant(node)
        if k is not None:
            choices.extend((k - 1, k, k + 1, hi - k, hi - k + 1))
    found = {}
    for x in dict.fromkeys(choices):
        if lo <= x <= hi:
            failed = stop(nodes, x, limit)
            if failed is not None:
                found.setdefault(id(failed), x)
    return found


def describe(f, event, number, limit):
    row = dict(id=number, at=event.at, reason=event.reason, evidence="unknown")
    node = event.node
    if not node or f.types.get(id(node)) != "usize":
        return row
    op, left, right = node.args
    if op not in OPS or id(left) not in f.intervals or id(right) not in f.intervals:
        return row
    a, b = f.intervals[id(left)], f.intervals[id(right)]
    row.update(op=op, operands_on_success=[list(a), list(b)])
    if round_down(node):
        row.update(evidence="safe", proof="quotient_times_divisor")
    elif op in ("/", "%") and b[0] > 0:
        row.update(evidence="safe", proof="positive_divisor")
    elif op not in ("/", "%"):
        low, high = arithmetic(op, a, b, False)
        if low >= 0 and high <= limit:
            row.update(evidence="safe", proof="word_bounds")
    return row


def report(c, name, bits=64, hi=None):
    if bits not in (32, 64) or type(bits) is not int:
        raise ValueError("expected 32 or 64 bits")
    limit = (1 << bits) - 1
    if name not in c.trace:
        raise ValueError("unknown function")
    if hi is not None and (type(hi) is not int or not 0 <= hi <= limit):
        raise ValueError("invalid scope")
    f = c.trace[name]
    plan = model(c.fns[name], limit)
    found = probes(plan, limit) if plan else {}
    rows = []
    for event in f.events:
        if event.reason not in ("overflow", "zero divisor") and not event.reason.startswith(
            "range "
        ):
            continue
        if f.lines[event.index] != event.line or event.line not in c.done[name]:
            raise ValueError("unsupported emission path")
        row = describe(f, event, len(rows) + 1, limit)
        if plan:
            arg, t, nodes = plan
            x = found.get(id(event.node))
            if event.reason.startswith("range ") and ranged(t):
                lo, high = bounds(t)
                x = high + 1 if high < limit else 0 if lo else None
                if x is None:
                    row.update(evidence="safe", proof="word_bounds")
            if x is not None:
                if row["evidence"] == "safe":
                    raise AssertionError("witness contradicts local proof")
                row.update(evidence="witness", input=x)
        rows.append(row)
    result = dict(function=name, bits=bits, model="scalar" if plan else "unavailable", checks=rows)
    if plan:
        arg, t, nodes = plan
        result.update(argument=arg, type=t)
        if hi is not None:
            facts = []
            for node in nodes:
                part = round_down(node)
                if part and part[0].op == "id" and part[1] > 1:
                    d = part[1]
                    facts.append(dict(at=node.pos, divisor=d, quotient_max=hi // d))
            result["scope"] = dict(assumed_hi=hi, projections=facts)
    return result


def explain(text, name, *, bits=64, hi=None):
    c = TraceCompiler(text)
    c.build(True)
    return report(c, name, bits, hi)


def brief(info):
    top = (1 << info["bits"]) - 1

    def number(x):
        return "MAX" if x == top else str(x)

    arg = info.get("argument", "?")
    lines = [f"{info['function']} usize{info['bits']}, проверок в C {len(info['checks'])}"]
    if info["model"] == "unavailable":
        lines.append("Первая ошибка неизвестна, модель недоступна.")
    for row in info["checks"]:
        label = f"#{row['id']} {row['at']} {row.get('op', '')} {row['reason']}"
        if row["evidence"] == "witness":
            why = f"первая остановка при {arg}={number(row['input'])}"
        elif row["evidence"] == "safe":
            why = (
                "безопасно после операндов, "
                + {
                    "quotient_times_divisor": "частное × делитель ≤ делимое",
                    "word_bounds": "вмещается в слово",
                    "positive_divisor": "делитель положителен",
                }[row["proof"]]
            )
        else:
            why = "достижимость неизвестна"
        lines.append(label + " — " + why)
    if "scope" in info:
        scope = info["scope"]
        for item in scope["projections"]:
            d, q = item["divisor"], item["quotient_max"]
            lines.append(
                f"Если {arg}≤{scope['assumed_hi']}, {arg}/{d}≤{q}. Дополнительный % {q + 1} после деления сохраняет частное в этой области. Вне неё поведение может измениться."
            )
    return "\n".join(lines)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("source", type=Path)
    p.add_argument("function")
    p.add_argument("--bits", type=int, choices=(32, 64), default=64)
    p.add_argument("--hi", type=int)
    p.add_argument("--brief", action="store_true")
    args = p.parse_args()
    try:
        info = explain(args.source.read_text(), args.function, bits=args.bits, hi=args.hi)
        print(brief(info) if args.brief else json.dumps(info, ensure_ascii=False, indent=2))
    except (OSError, ValueError) as exc:
        p.error(str(exc))
