"""Cache fields of a valid disjoint descriptor, never an array element."""

from functools import partial

from ir01 import optimize
from versus_c.llvm01.scalar import module
from versus_c.llvm01.write import Writer, MUT, validate

MODES = ("llvm", "length", "data", "snapshot")


class Fixed(Writer):
    def __init__(self, *args, mode, choice):
        super().__init__(*args, choice=choice)
        self.mode = mode
        self.fields = {}

    def block(self, region):
        if region == 0 and self.mode != "llvm":
            params = [v for v in self.ir.ops if v.op == "param" and v.type == MUT]
            # validate restricts all indexing to this one parameter and
            # excludes operations that resize, move or replace a descriptor.
            ops = {v.op for v in self.ir.ops}
            if params and "index" in ops and "call" not in ops:
                ref = f"%arg{params[0].id}"
                if self.mode != "data":
                    self.fields[1] = super().member(ref, 1, "i64")
                if self.mode != "length":
                    self.fields[2] = super().member(ref, 2, "ptr")
        super().block(region)

    def member(self, ref, number, ty):
        if number in self.fields:
            return self.fields[number]
        return super().member(ref, number, ty)


def lower(text, mode, *, library=True, multiple=False):
    if mode not in MODES:
        raise ValueError(mode)
    graphs = optimize(text, compact=True, library=library)[1]
    choice = "multiple" if multiple else "llvm"
    return module(
        graphs,
        library,
        emitter=partial(Fixed, mode=mode, choice=choice),
        validate=validate,
    )
