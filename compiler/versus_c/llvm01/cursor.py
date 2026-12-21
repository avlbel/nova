"""Isolated controls for stable fields and a trailing cursor in one loop."""

from dataclasses import dataclass
from functools import partial

from ir01 import checked_graphs
from llvm_backend01 import external, records, scalar, write
from llvm_backend01.loops import binary, body_rows, initial, literal, read
from nova01 import deref, inner

MODES = ("llvm", "fields", "bound", "both")


@dataclass(frozen=True)
class Plan:
    loop: int
    param: int
    indices: frozenset
    increments: frozenset


def plan(ir):
    """Run only after library validation. No indirect writes to scalar locals."""
    loops = [v for v in ir.ops if v.op in ("loop", "while")]
    if len(loops) != 1:
        return None
    loop = loops[0]
    if (
        loop.op != "while"
        or loop.scope != 0
        or any(v.op in ("break", "continue", "call") for v in ir.ops)
    ):
        return None
    (test,) = ir.inputs(loop)
    if not binary(test, "<"):
        return None
    source, length = ir.inputs(test)
    if source.op != "id" or length.op != "field" or length.tag != "len":
        return None
    (array,) = ir.inputs(length)
    if array.op != "id" or not array.type.startswith("Array<"):
        return None
    param = ir.ops[array.root]
    if param.op != "param" or param.type != "&mut " + array.type:
        return None
    body = list(body_rows(ir, loop.regions[0]))
    if not body or any(v.op == "method" and v.scope != 0 for v in ir.ops):
        return None
    steps = {v.id for v in body}
    writes = {}
    stores = []
    for v in ir.ops:
        if v.op != "assign":
            continue
        _, dest = ir.inputs(v)
        if dest.op == "id":
            writes.setdefault(dest.root, []).append(v)
        if v.id in steps and dest.op == "index" and dest.root == param.id:
            stores.append(dest)

    def advance(root):
        changes = writes.get(root, [])
        if (
            initial(ir, root, loop) != 0
            or len(changes) != 1
            or changes[0].id not in steps
        ):
            return None
        rhs, _ = ir.inputs(changes[0])
        if binary(rhs, "+"):
            a, b = ir.inputs(rhs)
            if read(a, root) and literal(b) == 1:
                return changes[0], rhs

    primary = advance(source.root)
    if not primary or primary[0].id != ir.regions[loop.regions[0]][-1]:
        return None
    safe = set()
    adds = set()
    # With one unconditional +1 at the end and at most one trailing +1
    # anywhere in the body, dst <= src on entry. Only stores before that
    # trailing increment have dst <= src < len. No fact survives the loop.
    for dest in stores:
        _, index = ir.inputs(dest)
        if index.op != "id" or index.root == source.root:
            continue
        step = advance(index.root)
        if step and dest.id < step[0].id:
            safe.add(dest.id)
            adds.add(step[1].id)
    if safe:
        return Plan(loop.id, param.id, frozenset(safe), frozenset(adds))


class Control:
    def __init__(self, *args, mode, **kwargs):
        super().__init__(*args, **kwargs)
        self.mode = mode
        self.plan = plan(self.ir) if mode != "llvm" else None
        self.fields = {}

    def loop(self, v):
        if self.plan and v.id == self.plan.loop and self.mode in ("fields", "both"):
            ref = f"%arg{self.plan.param}"
            self.fields = {
                1: super().member(ref, 1, "i64"),
                2: super().member(ref, 2, "ptr"),
            }
        super().loop(v)
        self.fields = {}

    def member(self, ref, number, ty):
        if number in self.fields:
            return self.fields[number]
        return super().member(ref, number, ty)

    def guard_index(self, v, index, at, ref):
        if self.plan and self.mode in ("bound", "both") and v.id in self.plan.indices:
            return
        return super().guard_index(v, index, at, ref)

    def binary(self, v):
        if (
            self.plan
            and self.mode in ("bound", "both")
            and v.id in self.plan.increments
        ):
            x, y = self.ir.inputs(v)
            return self.temp(f"add nuw i64 {self.expr(x)}, {self.expr(y)}")
        return super().binary(v)


class Words(Control, external.External):
    pass


class Rows(Control, external.RecordExternal):
    pass


def lower(text, mode, *, rows=Rows):
    if mode not in MODES:
        raise ValueError(mode)
    graphs = checked_graphs(text, library=True)
    arrays = {
        deref(v.type)
        for g in graphs.values()
        for v in g.ops
        if v.op == "param" and deref(v.type).startswith("Array<")
    }
    if len(arrays) != 1:
        return external.emit(graphs)
    array = next(iter(arrays))
    if array == write.ARRAY:
        emitter = partial(Words, mode=mode, choice="llvm")
        validate = partial(write.validate, resize=True)
    else:
        shape = records.Shape(next(iter(graphs.values())).f.comp, inner(array))
        emitter = partial(rows, mode=mode, choice="llvm", shape=shape)
        validate = partial(shape.validate, main=False)
    return scalar.module(graphs, True, emitter=emitter, validate=validate)
