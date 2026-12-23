"""Common, proven addition after one condition. Preserve both assignments."""

from collections import Counter
from dataclasses import dataclass

import emit
from proof import literal, shrinking


@dataclass(frozen=True)
class Pair:
    root: int
    values: tuple
    sites: tuple


def choices(ir, proofs):
    """Key by condition, never by its spelling or position in source."""
    selected = {}
    if not proofs:
        return selected
    for op in ir.ops:
        if op.op != "if" or len(op.regions) != 2:
            continue
        arms = [ir.regions[r] for r in op.regions]
        if not all(arms):
            continue
        left, right = [ir.ops[a[0]] for a in arms]
        if left.op != "assign" or right.op != "assign" or left.root != right.root:
            continue
        adds = [ir.inputs(x)[0] for x in (left, right)]
        if any(
            a.id not in proofs or proofs[a.id].accumulator != left.root for a in adds
        ):
            continue
        selected[ir.inputs(op)[0].id] = Pair(
            left.root,
            tuple(literal(ir.inputs(a)[1]) for a in adds),
            tuple(a.id for a in adds),
        )
    return selected


def analyze(ir):
    return choices(ir, shrinking(ir))


class Local(emit.ir01.Output.local_class):
    def condition(self, expr):
        cond, bindings = super().condition(expr)
        ir, pairs = self.comp.choices[self.function_name]
        pair = pairs.get(id(expr))
        if pair:
            assert not bindings
            acc = ir.ops[pair.root].tag
            yes, no = pair.values
            for value in (yes, no):
                self.emit(
                    f'_Static_assert(UINT64_C({value})<=SIZE_MAX,"usize literal");'
                )
            rhs = self.temp(
                "usize",
                f"v_{acc} + ({cond.c} ? (size_t)UINT64_C({yes}) : (size_t)UINT64_C({no}))",
            )
            for key in pair.sites:
                self.comp.common[ir.sites[key]] = rhs
        return cond, bindings

    def binary(self, x, want):
        if id(x) in self.comp.common:
            return self.comp.common[id(x)]
        return super().binary(x, want)


class Output(emit.ir01.Output):
    local_class = Local


def c11(src):
    _, reference, _ = emit.c11(src)
    base, graphs = emit.ir01.optimize(src, compact=True)
    obj = Output(src, compact=True, _parsed=base.program)
    obj.narrow, obj.trace, obj.plans = Counter(), {}, base.plans
    obj.eliminate, obj.lookup = True, {}
    obj.choices, obj.common = {}, {}
    decisions = {}
    for name, ir in graphs.items():
        proofs = shrinking(ir)
        obj.plans[name].safe.update(ir.sites[i] for i in proofs)
        decisions[name] = choices(ir, proofs)
        obj.choices[name] = ir, {ir.sites[i]: p for i, p in decisions[name].items()}
    output = obj.build(True)
    assert obj.info == base.info
    if not any(decisions.values()):
        assert reference == output
    return reference, output, decisions


class Select(emit.Decay):
    def __init__(self, *args):
        super().__init__(*args)
        self.choices = choices(self.ir, self.decay)
        self.common = {}

    def expr(self, v):
        if v.id in self.common:
            return self.common[v.id]
        value = super().expr(v)
        if v.id in self.choices:
            p = self.choices[v.id]
            yes, no = p.values
            inc = self.temp(f"select i1 {value}, i64 {yes}, i64 {no}")
            acc = self.temp(f"load i64, ptr %slot{p.root}")
            result = self.temp(f"add nuw i64 {acc}, {inc}")
            for key in p.sites:
                self.common[key] = result
        return value


def llvm(src):
    _, reference, _ = emit.llvm(src)
    graphs = emit.ir01.checked_graphs(src, library=True)
    output = emit.scalar.module(graphs, True, emitter=Select)
    decisions = {k: analyze(ir) for k, ir in graphs.items()}
    if not any(decisions.values()):
        assert reference == output
    return reference, output, decisions


def checks(src, count):
    info = {}
    for path in (c11, llvm):
        a, b, decisions = path(src)
        assert len(decisions["apply"]) == count, (src, decisions)
        if not count:
            assert a == b
        elif path is c11:
            assert (
                b.count(" ? (size_t)UINT64_C(") - a.count(" ? (size_t)UINT64_C(")
                == count
            )
        else:
            assert b.count("select i1") - a.count("select i1") == count
            assert a.count("add nuw") - b.count("add nuw") == count
        info[path.__name__] = a, b
    return info
