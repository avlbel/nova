"""Restricted specialization of one call after validation, preserving the public definition."""

from dataclasses import dataclass
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from impact.why.explain import model
from intervals01 import MAX, arithmetic
from nova01 import Error
from versus_c.call_range.project import ProjectCompiler, ProjectFunction, mask

MAX32 = 2**32 - 1


@dataclass(frozen=True)
class Proof:
    result: tuple
    nodes: list

    def render(self, argument, width):
        names = {}
        for node in self.nodes:
            if node.op == "id":
                text = argument
            elif node.op == "literal":
                text = f"(({width}){int(node.args[0])})"
            else:
                op, left, right = node.args
                text = f"({names[id(left)]} {op} {names[id(right)]})"
            names[id(node)] = text
        return names[id(self.nodes[-1])]


def fits(interval):
    low, high = interval
    return 0 <= low <= high <= MAX32


def bound(fn, interval):
    if not fits(interval) or list(fn[1].values()) != ["usize"]:
        return None
    tree = model(fn, MAX)
    if tree is None:
        return None
    _, _, nodes = tree
    limits = {}
    for node in nodes:
        if node.op == "id":
            current = interval
        elif node.op == "literal":
            current = (int(node.args[0]),) * 2
        else:
            op, left, right = node.args
            a, b = limits[id(left)], limits[id(right)]
            if op in ("/", "%") and b[0] == 0:
                return None
            current = arithmetic(op, a, b, ordered=False)
        if not fits(current):
            return None
        limits[id(node)] = current
    return Proof(limits[id(nodes[-1])], nodes)


class InlineFunction(ProjectFunction):
    def __init__(self, *args):
        self.ready = None
        super().__init__(*args)

    def value(self, x, want=None, *, checked_by_callee=False):
        before = len(self.comp.uses)
        v = super().value(x, want, checked_by_callee=checked_by_callee)
        if not (checked_by_callee and self.current_call and x is self.current_call[2]):
            return v
        # A nested argument may itself have had a projection. Identify this use
        # by the actual node and bounds, never by the last callee's name alone.
        interval = self.intervals.get(id(x))
        if mask(interval) is None or len(self.comp.uses) == before:
            return v
        _, target, _ = self.current_call
        use = self.comp.uses[-1]
        assert use.target == target and use.interval == interval and use.argument == x.pos
        proof = bound(self.comp.fns[target], interval)
        if proof:
            self.ready = use, proof, v.c
        return v

    def temp(self, t, c, *args, **kwargs):
        if self.ready is not None:
            use, proof, operand = self.ready
            self.ready = None
            # The normal compiler has already checked the call and propagated
            # metadata. If that path changes shape, retain the original call.
            if t == "usize" and c == f"fn_{use.target}({operand})":
                local = "call_arg_" + str(len(self.comp.inlined))
                width = self.comp.width
                self.emit(f"{width} {local} = ({width})({operand});")
                c = proof.render(local, width)
                self.comp.inlined.append((use, proof.result))
        return super().temp(t, c, *args, **kwargs)


class NarrowCompiler(ProjectCompiler):
    width = "uint32_t"

    def __init__(self, text):
        super().__init__(text)
        self.inlined = []

    def checked_function(self, k, params, ret, body):
        f = InlineFunction(self, k, params, ret)
        if not f.block(body, set()) and ret != "void":
            raise Error(self.fns[k][0], "missing return")
        return f


class WordCompiler(NarrowCompiler):
    width = "size_t"
