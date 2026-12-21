"""An isolated length guard on a single bounded update of an accumulator."""

from collections import Counter
from functools import partial

from ir01 import optimize
from versus_c.llvm01.borrow import Borrowed, length, validate
from versus_c.llvm01.loops import TOP, binary, body_rows, initial, literal, read
from versus_c.llvm01.scalar import module


def update(ir, stmt, writes):
    if stmt.op != "assign" or writes[stmt.root] != 1:
        return None
    add = ir.inputs(stmt)[0]
    if binary(add, "+") and read(ir.inputs(add)[0], stmt.root):
        return add


def bound(ir, v):
    if binary(v, "%"):
        d = literal(ir.inputs(v)[1])
        if d:
            return d - 1
    return literal(v)


def plan(ir, loop):
    if loop.op != "while" or loop.scope != 0:
        return
    (test,) = ir.inputs(loop)
    if not binary(test, "<") or any(v.op == "call" for v in ir.ops):
        return
    i, n = ir.inputs(test)
    if i.op != "id" or initial(ir, i.root, loop) != 0 or not length(ir, n):
        return
    scope = loop.regions[0]
    rows = list(body_rows(ir, scope))
    if not rows or any(v.op in ("loop", "while", "continue") for v in rows):
        return
    writes = Counter(v.root for v in ir.ops if v.op == "assign")
    step = ir.ops[ir.regions[scope][-1]]
    inc = update(ir, step, writes)
    if not inc or step.root != i.root or literal(ir.inputs(inc)[1]) != 1:
        return
    # Each non-exiting path reaches the last statement. Thus every other
    # assignment in this acyclic body executes at most n times.
    for stmt in rows:
        if stmt == step or not (add := update(ir, stmt, writes)):
            continue
        base = initial(ir, stmt.root, loop)
        upper = bound(ir, ir.inputs(add)[1])
        if base is not None and upper is not None:
            limit = (TOP - base) // upper if upper else TOP
            return n, add.id, limit


class Accumulated(Borrowed):
    versioning = True

    def loop(self, v):
        match = plan(self.ir, v)
        if not match or (not self.versioning and match[2] < TOP):
            return super().loop(v)
        n, add, limit = match
        if limit < TOP:
            fast, slow, done = self.fresh(), self.fresh(), self.fresh()
            self.branch(self.temp(f"icmp ule i64 {self.expr(n)}, {limit}"), fast, slow)
            self.start(fast)
        self.sums[add] = TOP
        super().loop(v)
        del self.sums[add]
        if limit < TOP:
            self.jump(done)
            self.start(slow)
            super().loop(v)
            self.jump(done)
            self.start(done)


def lower(text, *, library=True, multiple=False):
    graphs = optimize(text, compact=True, library=library)[1]
    choice = "multiple" if multiple else "llvm"
    return module(
        graphs, library, emitter=partial(Accumulated, choice=choice), validate=validate
    )


class Single(Accumulated):
    versioning = False


def single(text, *, library=True, multiple=False):
    graphs = optimize(text, compact=True, library=library)[1]
    choice = "multiple" if multiple else "llvm"
    return module(
        graphs, library, emitter=partial(Single, choice=choice), validate=validate
    )
