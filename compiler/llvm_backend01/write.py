"""Exclusive array access. Only the closed root backend permits resizing."""

from functools import partial

from ir01 import checked_graphs
from llvm_backend01.borrow import ARRAY, REF, Borrowed, borrowed_op
from llvm_backend01.scalar import Unsupported, module, supported

MUT = "&mut " + ARRAY
REFERENCES = (REF, MUT)


def parameter(ir, v):
    return (
        v.op == "id"
        and v.type in (ARRAY, MUT)
        and ir.ops[v.root].op == "param"
        and ir.ops[v.root].type == MUT
    )


def exclusive_op(ir, v):
    if borrowed_op(ir, v) or parameter(ir, v) or (v.op == "param" and v.type == MUT):
        return True
    if v.op == "unary" and (v.tag, v.type) in (("&mut ", MUT), ("&", REF)):
        return parameter(ir, ir.inputs(v)[0])
    if v.op == "index" or (v.op == "field" and v.tag == "len"):
        return v.type == "usize" and parameter(ir, ir.inputs(v)[0])
    if v.op == "assign":
        rhs, place = ir.inputs(v)
        return (
            place.op == "index"
            and rhs.type == place.type == "usize"
            and parameter(ir, ir.inputs(place)[0])
        )
    return False


def validate(ir, *, resize=False):
    if sum(v.op == "param" and v.type in REFERENCES for v in ir.ops) > 1:
        raise Unsupported("only one array parameter per function")

    def allowed(ir, v):
        if resize and v.op == "method" and v.tag in ("push", "truncate", "remove"):
            args = ir.inputs(v)
            return (
                len(args) == 2
                and parameter(ir, args[0])
                and args[1].type == "usize"
                and v.type == "void"
            )
        return exclusive_op(ir, v)

    supported(ir, extra=allowed)


class Writer(Borrowed):
    types = {**Borrowed.types, MUT: "ptr"}

    def expr(self, v):
        if v.op == "unary" and v.type in REFERENCES:
            # Front end has checked the reborrow. The pointer is unchanged.
            return self.expr(self.ir.inputs(v)[0])
        return super().expr(v)

    def assign(self, v, value):
        if v.op == "assign":
            place = self.ir.inputs(v)[1]
            if place.op == "index":
                address = self.address(place)
                self.emit(f"store {self.cell} {value}, ptr {address}")
                return
        super().assign(v, value)


def lower(text, *, library=True, multiple=False):
    graphs = checked_graphs(text, library=library)
    choice = "multiple" if multiple else "llvm"
    return module(
        graphs, library, emitter=partial(Writer, choice=choice), validate=validate
    )
