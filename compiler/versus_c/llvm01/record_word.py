"""Isolate loop unrolling and whole-cell copies on little-endian Linux LP64."""

from functools import partial

from llvm_backend01 import records, scalar
from versus_c.llvm01 import cursor

MODES = ("llvm", "both", "single", "word", "combined")


def eligible(ir, shape):
    if shape.width not in (2, 4, 8):
        return False
    if sum(records.MEMORY[t][1] for t in shape.fields.values()) != shape.width:
        return False
    for v in ir.ops:
        if v.op == "record" or (v.op == "method" and v.tag == "push"):
            return False
        if v.op == "assign" and ir.inputs(v)[1].op == "field":
            return False
    return True


class Rows(cursor.Rows):
    def __init__(self, *args, control, **kwargs):
        super().__init__(*args, **kwargs)
        self.single = self.plan is not None and control in ("single", "combined")
        self.word = (
            self.plan is not None
            and control in ("word", "combined")
            and eligible(self.ir, self.shape)
        )
        if self.word:
            self.cell = f"i{self.width * 8}"
            self.types[self.shape.name] = self.cell

    def loop(self, v):
        super().loop(v)
        if self.single:
            # Scalar.loop ended the back edge immediately before the exit label.
            if not self.lines[-2].strip().startswith("br label "):
                return
            k = sum(s.startswith("!") for s in self.intrinsics)
            self.intrinsics.add(
                f'!{k} = distinct !{{!{k}, !{{!"llvm.loop.unroll.disable"}}}}'
            )
            self.lines[-2] += f", !llvm.loop !{k}"

    def expr(self, v):
        if self.word and v.op == "index":
            return self.temp(
                f"load {self.cell}, ptr {self.address(v)}, align {self.shape.alignment}"
            )
        if self.word and v.op == "field":
            (base,) = self.ir.inputs(v)
            if base.type == self.shape.name:
                x = self.expr(base)
                shift = self.shape.offset[v.tag] * 8
                if shift:
                    x = self.temp(f"lshr {self.cell} {x}, {shift}")
                ty = scalar.TYPES[v.type]
                return (
                    x
                    if ty == self.cell
                    else self.temp(f"trunc {self.cell} {x} to {ty}")
                )
        return super().expr(v)

    def assign(self, v, value):
        if self.word and v.op == "assign":
            place = self.ir.inputs(v)[1]
            if place.op == "index":
                address = self.address(place)
                self.emit(
                    f"store {self.cell} {value}, ptr {address}, align {self.shape.alignment}"
                )
                return
        return super().assign(v, value)


def lower(text, mode):
    if mode not in MODES:
        raise ValueError(mode)
    if mode in ("llvm", "both"):
        return cursor.lower(text, mode)
    return cursor.lower(text, "both", rows=partial(Rows, control=mode))
