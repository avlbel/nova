"""Two independent controls for adjacent records. Research profiles only."""

from dataclasses import dataclass
from functools import partial

from llvm_backend01 import records
from llvm_backend01.loops import binary, literal, read
from versus_c.llvm01 import cursor, record_word, short_passes

CANDIDATES = ("narrow", "trim", "joint")


@dataclass(frozen=True)
class Bound:
    test: int
    condition: int
    indices: frozenset
    additions: frozenset


def bound(ir, plan):
    # cursor.plan guarantees one stable array, a final unit increment,
    # no other changes to the induction variable and no inner loops.
    loop = ir.ops[plan.loop]
    (test,) = ir.inputs(loop)
    counter, _ = ir.inputs(test)
    root = counter.root
    body = ir.regions[loop.regions[0]]
    if len(body) != 3:
        return None
    local, branch, step = (ir.ops[i] for i in body)
    if (
        local.op != "let"
        or branch.op != "if"
        or any(ir.regions[k] for k in branch.regions[1:])
    ):
        return None
    if any(v.root == root for v in ir.ops[step.id + 1 :]):
        return None
    (current,) = ir.inputs(local)
    if current.op != "index" or current.root != plan.param:
        return None
    if not read(ir.inputs(current)[1], root):
        return None

    def successor(v):
        if not binary(v, "+"):
            return False
        x, y = ir.inputs(v)
        return read(x, root) and literal(y) == 1

    (condition,) = ir.inputs(branch)
    if not binary(condition, "&&"):
        return None
    limit, _ = ir.inputs(condition)
    if not binary(limit, "<"):
        return None
    next_at, size = ir.inputs(limit)
    if not successor(next_at) or (size.op, size.tag, size.root) != (
        "field",
        "len",
        plan.param,
    ):
        return None
    (array,) = ir.inputs(size)
    if array.op != "id" or not array.type.startswith("Array<"):
        return None
    # In the retained iterations both positions are in bounds. Stop before
    # the step and never extend a fact to an expression outside the loop.
    indices = set()
    adds = set()
    for v in ir.ops[limit.id + 1 : step.id]:
        if v.op == "index" and v.root == plan.param:
            at = ir.inputs(v)[1]
            if successor(at):
                indices.add(v.id)
                adds.add(at.id)
    return Bound(test.id, condition.id, frozenset(indices), frozenset(adds))


class Rows(record_word.Rows):
    def __init__(self, *args, variant, **kwargs):
        super().__init__(*args, control="word", **kwargs)
        self.narrow = self.word and variant in ("narrow", "joint")
        self.bound = (
            bound(self.ir, self.plan)
            if self.word and variant in ("trim", "joint")
            else None
        )

    def expr(self, v):
        if self.narrow and v.op == "field":
            (base,) = self.ir.inputs(v)
            if base.op == "index" and base.type == self.shape.name:
                ptr = self.address(base)
                offset = self.shape.offset[v.tag]
                ty, size = records.MEMORY[v.type]
                address = self.temp(f"getelementptr i8, ptr {ptr}, i64 {offset}")
                value = self.temp(f"load {ty}, ptr {address}, align {size}")
                if v.type == "bool":
                    return self.temp(f"trunc i8 {value} to i1")
                return value
        return super().expr(v)

    def guard_index(self, v, index, at, ref):
        if self.bound and v.id in self.bound.indices:
            return
        return super().guard_index(v, index, at, ref)

    def binary(self, v):
        if self.bound:
            x, y = self.ir.inputs(v)
            if v.id == self.bound.test:
                at, n = self.expr(x), self.expr(y)
                nonzero = self.temp(f"icmp ne i64 {n}, 0")
                decrement = self.temp(f"zext i1 {nonzero} to i64")
                pairs = self.temp(f"sub nuw i64 {n}, {decrement}")
                return self.temp(f"icmp ult i64 {at}, {pairs}")
            if v.id == self.bound.condition:
                return self.expr(y)
            if v.id in self.bound.additions:
                return self.temp(f"add nuw i64 {self.expr(x)}, {self.expr(y)}")
        return super().binary(v)


class Profile(short_passes.Short):
    MODES = ("llvm", "route", *CANDIDATES)
    settings = {
        "llvm": short_passes.Short.settings["llvm"],
        **dict.fromkeys(MODES[1:], short_passes.Short.settings["route"]),
    }

    def lower(self, text, mode):
        if mode not in CANDIDATES:
            return super().lower(text, mode)
        self.mode = mode
        return cursor.lower(text, "both", rows=partial(Rows, variant=mode))


class Checked(Profile, short_passes.Checked):
    pass


class CurrentRows(Rows):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, variant="joint", **kwargs)
        self.current_id = None
        if self.bound:
            (body,) = self.ir.ops[self.plan.loop].regions
            first = self.ir.ops[self.ir.regions[body][0]]
            (current,) = self.ir.inputs(first)
            self.current_id = current.id

    def guard_index(self, v, index, at, ref):
        if v.id == self.current_id:
            return
        return super().guard_index(v, index, at, ref)


class Current(Profile):
    MODES = (*Profile.MODES, "current")
    settings = {**Profile.settings, "current": Profile.settings["joint"]}

    def lower(self, text, mode):
        if mode != "current":
            return super().lower(text, mode)
        self.mode = mode
        return cursor.lower(text, "both", rows=CurrentRows)


class CurrentChecked(Current, short_passes.Checked):
    pass
