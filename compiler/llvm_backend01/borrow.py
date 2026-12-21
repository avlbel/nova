"""Direct read access to a caller-owned Array<usize> on Linux x86-64."""

from functools import partial

from ir01 import checked_graphs
from llvm_backend01.loops import Control
from llvm_backend01.scalar import TYPES, Unsupported, module, supported

ARRAY = "Array<usize>"
REF = "&" + ARRAY
# Match Array_0_usize in Nova's C11 output. NFrame is never read.
LAYOUT = "{ { ptr, i64, i64 }, i64, ptr }"


def borrowed_op(ir, v):
    if v.op == "param" and v.type == REF:
        return True
    if v.op == "id" and v.type in (ARRAY, REF):
        p = ir.ops[v.root]
        return p.op == "param" and p.type == REF
    if v.op == "field" and v.tag == "len" or v.op == "index":
        receiver = ir.ops[v.inputs[0]]
        return (
            v.type == "usize"
            and receiver.op == "id"
            and receiver.type == ARRAY
            and ir.ops[receiver.root].type == REF
        )
    return False


def validate(ir):
    if sum(v.op == "param" and v.type == REF for v in ir.ops) > 1:
        raise Unsupported("only one borrowed array parameter per function")
    supported(ir, extra=borrowed_op)


def length(ir, v):
    if v.op == "id" and ir.ops[v.root].op == "let":
        v = ir.inputs(ir.ops[v.root])[0]
    # borrow.validate restricts fields to the sole immutable array.
    return v.op == "field" and v.tag == "len"


class Borrowed(Control):
    cell = "i64"

    # The front end dereferences an array parameter implicitly for .len
    # and indexing. Both views use the exact same pointer to the descriptor.
    types = {**TYPES, REF: "ptr", ARRAY: "ptr"}

    def member(self, ref, number, ty):
        ptr = self.temp(f"getelementptr {LAYOUT}, ptr {ref}, i32 0, i32 {number}")
        return self.temp(f"load {ty}, ptr {ptr}")

    def address(self, v):
        array, index = self.ir.inputs(v)
        ref = self.expr(array)
        at = self.expr(index)
        self.guard_index(v, index, at, ref)
        data = self.member(ref, 2, "ptr")
        return self.temp(f"getelementptr {self.cell}, ptr {data}, i64 {at}")

    def guard_index(self, v, index, at, ref):
        length = self.member(ref, 1, "i64")
        self.trap_if(
            self.temp(f"icmp uge i64 {at}, {length}"), v.site, "index out of range"
        )

    def expr(self, v):
        if v.op == "field":
            (array,) = self.ir.inputs(v)
            return self.member(self.expr(array), 1, "i64")
        if v.op == "index":
            return self.temp(f"load {self.cell}, ptr {self.address(v)}")
        return super().expr(v)


def emit(graphs, library, *, multiple=False):
    choice = "multiple" if multiple else "llvm"
    return module(
        graphs, library, emitter=partial(Borrowed, choice=choice), validate=validate
    )


def lower(text, *, library=False, multiple=False):
    graphs = checked_graphs(text, library=library)
    return emit(graphs, library, multiple=multiple)
